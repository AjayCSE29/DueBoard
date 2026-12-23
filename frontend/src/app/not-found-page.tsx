import { Link } from 'react-router-dom'

import { BrandMark } from '../components/brand-mark'

export function NotFoundPage() {
  return (
    <main className="flex min-h-screen items-center justify-center bg-[#FAFAF5] px-4 py-12">
      <section className="w-full max-w-lg border border-neutral-200 bg-white p-6 sm:p-8">
        <BrandMark />
        <p className="mt-6 text-xs font-semibold tracking-wide text-[#2E7D32] uppercase">404</p>
        <h1 className="mt-1 text-2xl font-semibold tracking-tight text-[#333333]">
          Page not found
        </h1>
        <p className="mt-2 text-sm leading-6 text-neutral-600">
          The page you requested does not exist or is no longer available.
        </p>
        <Link
          to="/overview"
          className="mt-6 inline-flex min-h-10 items-center rounded-md border border-transparent bg-[#2E7D32] px-4 py-2 text-sm font-medium text-white hover:bg-[#256B2A] focus-visible:outline-2 focus-visible:outline-offset-2 focus-visible:outline-[#2E7D32]"
        >
          Return to overview
        </Link>
      </section>
    </main>
  )
}
