import {
  forwardRef,
  type InputHTMLAttributes,
  type SelectHTMLAttributes,
  type TextareaHTMLAttributes,
} from 'react'

import { cn } from '../../lib/cn'

const fieldClasses =
  'min-h-10 w-full rounded-md border border-neutral-300 bg-white px-3 py-2 text-sm text-[#333333] shadow-sm placeholder:text-neutral-400 focus-visible:border-[#2E7D32] focus-visible:outline-2 focus-visible:outline-offset-1 focus-visible:outline-[#2E7D32] disabled:cursor-not-allowed disabled:bg-neutral-100'

export const Input = forwardRef<HTMLInputElement, InputHTMLAttributes<HTMLInputElement>>(
  function Input({ className, ...props }, ref) {
    return <input ref={ref} className={cn(fieldClasses, className)} {...props} />
  },
)

export const Select = forwardRef<HTMLSelectElement, SelectHTMLAttributes<HTMLSelectElement>>(
  function Select({ className, children, ...props }, ref) {
    return (
      <select ref={ref} className={cn(fieldClasses, 'pr-8', className)} {...props}>
        {children}
      </select>
    )
  },
)

export const Textarea = forwardRef<
  HTMLTextAreaElement,
  TextareaHTMLAttributes<HTMLTextAreaElement>
>(function Textarea({ className, ...props }, ref) {
  return <textarea ref={ref} className={cn(fieldClasses, 'min-h-24', className)} {...props} />
})
