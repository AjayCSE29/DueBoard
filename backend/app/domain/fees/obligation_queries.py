from __future__ import annotations

import uuid
from dataclasses import dataclass
from datetime import date
from typing import Any

from sqlalchemy import (
    BigInteger,
    Column,
    ColumnElement,
    Date,
    MetaData,
    Row,
    Select,
    Table,
    Text,
    and_,
    func,
    select,
)
from sqlalchemy.dialects.postgresql import UUID as PostgreSQLUUID
from sqlalchemy.orm import Session

from app.core.errors import AppError
from app.domain.students.models import Student

_MAX_SQL_OFFSET = 2**63 - 1

_balances = Table(
    "fee_obligation_balances",
    MetaData(),
    Column("workspace_id", PostgreSQLUUID(as_uuid=True), nullable=False),
    Column("obligation_id", PostgreSQLUUID(as_uuid=True), nullable=False),
    Column("student_id", PostgreSQLUUID(as_uuid=True), nullable=False),
    Column("fee_structure_id", PostgreSQLUUID(as_uuid=True), nullable=True),
    Column("period_start", Date, nullable=False),
    Column("period_end", Date, nullable=False),
    Column("due_date", Date, nullable=False),
    Column("amount_paise", BigInteger, nullable=False),
    Column("lifecycle_status", Text, nullable=False),
    Column("paid_paise", BigInteger, nullable=False),
    Column("outstanding_paise", BigInteger, nullable=False),
    Column("settlement_status", Text, nullable=False),
)


@dataclass(frozen=True, slots=True)
class ObligationLedgerItem:
    id: uuid.UUID
    workspace_id: uuid.UUID
    student_id: uuid.UUID
    student_name: str
    student_status: str
    fee_structure_id: uuid.UUID | None
    period_start: date
    period_end: date
    due_date: date
    amount_paise: int
    lifecycle_status: str
    paid_paise: int
    outstanding_paise: int
    settlement_status: str


@dataclass(frozen=True, slots=True)
class ObligationPage:
    obligations: list[ObligationLedgerItem]
    total: int
    page: int
    page_size: int
    total_pages: int


def _base_statement(workspace_id: uuid.UUID) -> Select[Any]:
    return (
        select(
            _balances.c.obligation_id.label("id"),
            _balances.c.workspace_id,
            _balances.c.student_id,
            Student.display_name.label("student_name"),
            Student.status.label("student_status"),
            _balances.c.fee_structure_id,
            _balances.c.period_start,
            _balances.c.period_end,
            _balances.c.due_date,
            _balances.c.amount_paise,
            _balances.c.lifecycle_status,
            _balances.c.paid_paise,
            _balances.c.outstanding_paise,
            _balances.c.settlement_status,
        )
        .select_from(
            _balances.join(
                Student,
                and_(
                    Student.workspace_id == _balances.c.workspace_id,
                    Student.id == _balances.c.student_id,
                ),
            )
        )
        .where(_balances.c.workspace_id == workspace_id)
    )


def _to_item(row: Row[Any]) -> ObligationLedgerItem:
    return ObligationLedgerItem(
        id=row.id,
        workspace_id=row.workspace_id,
        student_id=row.student_id,
        student_name=row.student_name,
        student_status=row.student_status,
        fee_structure_id=row.fee_structure_id,
        period_start=row.period_start,
        period_end=row.period_end,
        due_date=row.due_date,
        amount_paise=row.amount_paise,
        lifecycle_status=row.lifecycle_status,
        paid_paise=row.paid_paise,
        outstanding_paise=row.outstanding_paise,
        settlement_status=row.settlement_status,
    )


def list_obligations(
    session: Session,
    workspace_id: uuid.UUID,
    *,
    student_id: uuid.UUID | None = None,
    lifecycle_status: str | None = None,
    settlement_status: str | None = None,
    due_from: date | None = None,
    due_to: date | None = None,
    student_status: str | None = None,
    page: int = 1,
    page_size: int = 25,
) -> ObligationPage:
    if page < 1:
        raise AppError(422, "validation_error", "Page must be at least 1.")
    if page_size < 1 or page_size > 100:
        raise AppError(422, "validation_error", "Page size must be between 1 and 100.")
    if page > 1 and (page - 1) > _MAX_SQL_OFFSET // page_size:
        raise AppError(422, "validation_error", "Page is too large.")
    if due_from is not None and due_to is not None and due_from > due_to:
        raise AppError(422, "validation_error", "due_from cannot be after due_to.")

    offset = (page - 1) * page_size
    statement = _base_statement(workspace_id)
    conditions: list[ColumnElement[bool]] = []
    if student_id is not None:
        conditions.append(_balances.c.student_id == student_id)
    if lifecycle_status is not None:
        conditions.append(_balances.c.lifecycle_status == lifecycle_status)
    if settlement_status is not None:
        conditions.append(_balances.c.settlement_status == settlement_status)
    if due_from is not None:
        conditions.append(_balances.c.due_date >= due_from)
    if due_to is not None:
        conditions.append(_balances.c.due_date <= due_to)
    if student_status is not None:
        conditions.append(Student.status == student_status)

    if conditions:
        statement = statement.where(*conditions)

    total = int(session.scalar(select(func.count()).select_from(statement.subquery())) or 0)
    rows = session.execute(
        statement.order_by(
            _balances.c.due_date,
            _balances.c.period_start,
            _balances.c.obligation_id,
        )
        .limit(page_size)
        .offset(offset)
    ).all()
    total_pages = (total + page_size - 1) // page_size if total else 0
    return ObligationPage(
        obligations=[_to_item(row) for row in rows],
        total=total,
        page=page,
        page_size=page_size,
        total_pages=total_pages,
    )


def get_obligation(
    session: Session,
    workspace_id: uuid.UUID,
    obligation_id: uuid.UUID,
) -> ObligationLedgerItem:
    row = session.execute(
        _base_statement(workspace_id).where(_balances.c.obligation_id == obligation_id)
    ).one_or_none()
    if row is None:
        raise AppError(404, "fee_obligation_not_found", "The fee obligation was not found.")
    return _to_item(row)
