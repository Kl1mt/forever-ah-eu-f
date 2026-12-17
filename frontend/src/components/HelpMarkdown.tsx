import { Children, isValidElement, type ReactNode } from 'react'
import Markdown, { type Components } from 'react-markdown'
import { Link } from 'react-router'
import { fillValues, splitId } from '@/lib/help'
import { useHelpValues } from '@/lib/queries'

/** Plain text of rendered children (for a heading's anchor). */
function textOf(node: ReactNode): string {
  return Children.toArray(node)
    .map((c) => (typeof c === 'string' || typeof c === 'number' ? String(c) : isValidElement<{ children?: ReactNode }>(c) ? textOf(c.props.children) : ''))
    .join('')
}

/** A heading with its anchor: "Tier {#tier}" -> id "tier", the suffix removed. */
function heading(Tag: 'h2' | 'h3') {
  return function Heading({ children }: { children?: ReactNode }) {
    const parts = Children.toArray(children)
    const last = parts[parts.length - 1]
    let id = splitId(textOf(children)).id
    if (typeof last === 'string') {
      const s = splitId(last)
      if (s.text !== last) {
        parts[parts.length - 1] = s.text
        id = s.id
      }
    }
    return (
      <Tag id={id} className="group scroll-mt-20">
        {parts}
        <a href={`#${id}`} className="ml-2 text-muted-foreground no-underline opacity-0 group-hover:opacity-100" aria-label="link to this section">
          #
        </a>
      </Tag>
    )
  }
}

const COMPONENTS: Components = {
  a: ({ href = '', children }) =>
    href.startsWith('/') ? (
      <Link to={href}>{children}</Link>
    ) : href.startsWith('#') ? (
      <a href={href}>{children}</a>
    ) : (
      <a href={href} target="_blank" rel="noreferrer">
        {children}
      </a>
    ),
  h2: heading('h2'),
  h3: heading('h3'),
}

/** A help article: Markdown with `{{key}}` values from the code (P12). Raw HTML in the
 * Markdown is not rendered. */
export function HelpMarkdown({ md }: { md: string }) {
  const values = useHelpValues()
  return (
    <div className="help-prose">
      <Markdown components={COMPONENTS}>{fillValues(md, values.data?.values ?? (values.isError ? {} : undefined))}</Markdown>
    </div>
  )
}
