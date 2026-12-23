import { zodResolver } from '@hookform/resolvers/zod'
import { ArrowRight, ShieldCheck } from 'lucide-react'
import { useState } from 'react'
import { useForm } from 'react-hook-form'
import { Navigate, useLocation, useNavigate } from 'react-router-dom'
import { z } from 'zod'

import { BrandMark } from '../../components/brand-mark'
import { Button } from '../../components/ui/button'
import { Field } from '../../components/ui/field'
import { Input } from '../../components/ui/input'
import { LoadingPage } from '../../app/loading-page'
import { useAuth } from './auth-context'

const signInSchema = z.object({
  email: z.string().trim().email('Enter a valid email address.'),
  password: z.string().min(1, 'Password is required.'),
})

type SignInValues = z.infer<typeof signInSchema>

export function SignInPage() {
  const auth = useAuth()
  const navigate = useNavigate()
  const location = useLocation()
  const [formError, setFormError] = useState<string | null>(null)
  const {
    register,
    handleSubmit,
    formState: { errors, isSubmitting },
  } = useForm<SignInValues>({
    resolver: zodResolver(signInSchema),
    defaultValues: { email: '', password: '' },
  })

  if (auth.status === 'loading') return <LoadingPage label="Checking your session" />
  if (auth.status === 'authenticated') {
    return <Navigate to="/overview" replace />
  }

  const onSubmit = handleSubmit(async (values) => {
    setFormError(null)
    try {
      await auth.signIn(values.email, values.password)
      const from = (location.state as { from?: { pathname?: string } } | null)?.from?.pathname
      void navigate(from && from.startsWith('/') ? from : '/overview', { replace: true })
    } catch (error) {
      setFormError(error instanceof Error ? error.message : 'Sign-in failed. Please try again.')
    }
  })

  return (
    <main className="grid min-h-screen bg-[#FAFAF5] lg:grid-cols-[minmax(0,1fr)_28rem]">
      <section className="hidden flex-col justify-between bg-[#1F3D2B] p-10 text-white lg:flex">
        <div>
          <BrandMark inverse />
          <p className="mt-10 max-w-md text-3xl leading-tight font-semibold tracking-tight">
            Fee records and payment reconciliation, with a human in control.
          </p>
          <p className="mt-4 max-w-md text-sm leading-6 text-emerald-50/80">
            Import statement evidence, review suggested matches, and confirm payments yourself.
            DueBoard never treats a suggestion as a completed payment.
          </p>
        </div>
        <div className="flex items-start gap-2.5 text-sm text-emerald-50/80">
          <ShieldCheck aria-hidden="true" className="mt-0.5 size-4 shrink-0" />
          <p>Workspace isolation, audited financial changes, and no client-side authority.</p>
        </div>
      </section>

      <section className="flex items-center justify-center px-4 py-10 sm:px-8">
        <div className="w-full max-w-sm">
          <div className="lg:hidden">
            <BrandMark />
          </div>
          <div className="mt-8 space-y-1 lg:mt-0">
            <h1 className="text-2xl font-semibold tracking-tight text-[#333333]">Sign in</h1>
            <p className="text-sm leading-6 text-neutral-600">
              Use the email and password for your DueBoard account.
            </p>
          </div>
          <form onSubmit={(event) => void onSubmit(event)} className="mt-6 space-y-4" noValidate>
            <Field label="Email" htmlFor="sign-in-email" error={errors.email?.message}>
              <Input
                id="sign-in-email"
                type="email"
                autoComplete="email"
                aria-invalid={Boolean(errors.email)}
                aria-describedby={errors.email ? 'sign-in-email-error' : undefined}
                {...register('email')}
              />
            </Field>
            <Field label="Password" htmlFor="sign-in-password" error={errors.password?.message}>
              <Input
                id="sign-in-password"
                type="password"
                autoComplete="current-password"
                aria-invalid={Boolean(errors.password)}
                aria-describedby={errors.password ? 'sign-in-password-error' : undefined}
                {...register('password')}
              />
            </Field>
            {formError ? (
              <p
                className="rounded-md border border-red-200 bg-red-50 px-3 py-2 text-sm text-red-800"
                role="alert"
              >
                {formError}
              </p>
            ) : null}
            <Button type="submit" className="w-full" loading={isSubmitting}>
              Sign in
              <ArrowRight aria-hidden="true" className="size-4" />
            </Button>
          </form>

          <div className="mt-6 border border-neutral-200 bg-white p-4">
            <h2 className="text-sm font-semibold text-[#333333]">Synthetic demo entry</h2>
            <p className="mt-1 text-sm leading-6 text-neutral-600">
              The demo workspace is not exposed in this build. The backend hides seeded demo data
              from ordinary tenant access and does not yet provide a safe public demo authorization
              boundary. A demo flow will be enabled only after that backend boundary exists.
            </p>
          </div>
          <p className="mt-6 text-xs leading-5 text-neutral-500">
            Access is enforced by the DueBoard API and database policies. This screen never grants
            workspace access by itself.
          </p>
        </div>
      </section>
    </main>
  )
}
