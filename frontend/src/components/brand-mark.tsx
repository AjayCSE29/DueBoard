export function BrandMark({
  compact = false,
  inverse = false,
}: {
  compact?: boolean
  inverse?: boolean
}) {
  return (
    <div className="flex items-center gap-2.5">
      <span
        aria-hidden="true"
        className="flex size-9 items-center justify-center rounded-md bg-[#2E7D32] text-base font-bold text-white"
      >
        D
      </span>
      {compact ? null : (
        <span
          className={
            inverse
              ? 'text-lg font-semibold tracking-tight text-white'
              : 'text-lg font-semibold tracking-tight text-[#333333]'
          }
        >
          DueBoard
        </span>
      )}
    </div>
  )
}
