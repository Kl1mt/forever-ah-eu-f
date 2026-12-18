import { Check, ChevronDown } from 'lucide-react'
import { Select as S } from 'radix-ui'
import { Children, Fragment, isValidElement } from 'react'
import type * as React from 'react'
import { fieldClass } from '@/components/ui/input'
import { overlayClass } from '@/components/ui/popover'
import { cn } from '@/lib/utils'

// The list component cannot hold an empty value; "" (Any, All) travels as this.
const EMPTY = '__empty__'
const enc = (v: unknown) => (v == null || v === '' ? EMPTY : String(v))
const dec = (v: string) => (v === EMPTY ? '' : v)

interface OptionProps {
  value?: string | number
  disabled?: boolean
  children?: React.ReactNode
  label?: string
}

/** A styled select (spec 09 section 2a: real components, not native controls). It keeps the
 * shape of a native one so forms read the same: `<option>` (and `<optgroup>`) children, a
 * string `value`, and `onChange` with `e.target.value`. The trigger carries `id`, so a
 * `<label htmlFor>` names it. */
export function Select({
  id,
  value,
  onChange,
  children,
  className,
  disabled,
  placeholder,
  ...aria
}: {
  id?: string
  value: string | number | null | undefined
  onChange: (e: { target: { value: string }; currentTarget: { value: string } }) => void
  children: React.ReactNode
  className?: string
  disabled?: boolean
  placeholder?: string
  'aria-label'?: string
  'aria-describedby'?: string
  'data-testid'?: string
  title?: string
}) {
  return (
    <S.Root
      value={enc(value)}
      disabled={disabled}
      onValueChange={(v) => {
        const target = { value: dec(v) }
        onChange({ target, currentTarget: target })
      }}
    >
      <S.Trigger id={id} data-value={dec(enc(value))} className={cn(fieldClass, 'inline-flex items-center justify-between gap-2 text-left font-medium [&>span]:truncate', className)} {...aria}>
        <S.Value placeholder={placeholder ?? ' '} />
        <S.Icon asChild>
          <ChevronDown className="size-4 shrink-0 text-muted" />
        </S.Icon>
      </S.Trigger>
      <S.Portal>
        <S.Content
          position="popper"
          sideOffset={6}
          collisionPadding={8}
          className={cn(overlayClass, 'max-h-[min(22rem,var(--radix-select-content-available-height))] min-w-(--radix-select-trigger-width) overflow-hidden')}
        >
          <S.Viewport className="p-1">{items(children)}</S.Viewport>
        </S.Content>
      </S.Portal>
    </S.Root>
  )
}

function items(children: React.ReactNode): React.ReactNode {
  return Children.toArray(children).map((child, i) => {
    if (!isValidElement(child)) return null
    if (child.type === Fragment) return <Fragment key={child.key ?? i}>{items((child.props as OptionProps).children)}</Fragment>
    const p = child.props as OptionProps
    if (child.type === 'optgroup')
      return (
        <S.Group key={child.key ?? i}>
          <S.Label className="px-2.5 pt-2 pb-1 text-head font-medium text-muted">{p.label}</S.Label>
          {items(p.children)}
        </S.Group>
      )
    const v = enc(p.value ?? (typeof p.children === 'string' ? p.children : ''))
    return (
      <S.Item
        key={child.key ?? v}
        value={v}
        disabled={p.disabled}
        data-value={dec(v)}
        className="relative flex cursor-pointer items-center rounded-[8px] py-1.5 pr-8 pl-2.5 text-table outline-none select-none data-disabled:opacity-50 data-highlighted:bg-accent-soft data-[state=checked]:font-medium"
      >
        <S.ItemText>{p.children}</S.ItemText>
        <S.ItemIndicator className="absolute right-2.5">
          <Check className="size-3.5 text-accent-ink" />
        </S.ItemIndicator>
      </S.Item>
    )
  })
}
