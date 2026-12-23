import { ShieldCheck } from 'lucide-react'

function App() {
  return (
    <main className="min-h-screen bg-[#FAFAF5] px-6 py-16 text-[#333333]">
      <section className="mx-auto flex max-w-xl flex-col items-start gap-5 border border-neutral-200 bg-white p-8 shadow-sm">
        <span className="inline-flex items-center gap-2 rounded-md border border-emerald-200 bg-emerald-50 px-3 py-1 text-sm font-medium text-[#2E7D32]">
          <ShieldCheck aria-hidden="true" className="size-4" />
          Phase 1
        </span>
        <div className="space-y-2">
          <p className="text-sm font-medium tracking-wide text-[#2E7D32] uppercase">
            Fee operations and reconciliation
          </p>
          <h1 className="text-3xl font-semibold tracking-tight text-[#333333]">DueBoard</h1>
          <p className="max-w-md text-base leading-7 text-neutral-600">
            The engineering foundation is running. Product screens and financial workflows arrive in
            later phases.
          </p>
        </div>
      </section>
    </main>
  )
}

export default App
