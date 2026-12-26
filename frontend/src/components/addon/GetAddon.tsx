import { Download } from 'lucide-react'
import { Link } from 'react-router'
import { Path } from '@/components/addon/parts'
import { Button } from '@/components/ui/button'

/** From nothing to the first upload, in four steps. The help article says it in full. */
export function GetAddon() {
  const steps = [
    <>
      Download the addon and unpack its folder into{' '}
      <b>
        <Path of="World of Warcraft/_forever_/Interface/AddOns" />
      </b>
      . Start the game again.
    </>,
    <>Play as usual. Open the mailbox on each character that sells: a sale is known from its letter.</>,
    <>
      Log out or type <b>/reload</b>. The game writes the file only then.
    </>,
    <>Drop the file here, every evening or when you like. Nothing is booked before you press “Book”.</>,
  ]
  return (
    <>
      <ol className="flex max-w-3xl flex-col gap-3 text-sm text-muted [&_b]:font-medium [&_b]:text-text">
        {steps.map((step, i) => (
          <li key={i} className="flex gap-3">
            <span className="grid size-6 shrink-0 place-items-center rounded-full bg-surface-3 text-label font-semibold text-text" aria-hidden>
              {i + 1}
            </span>
            <span className="min-w-0 pt-0.5">{step}</span>
          </li>
        ))}
      </ol>
      <div className="mt-4 flex flex-wrap items-center gap-x-4 gap-y-2">
        <Button variant="secondary" className="max-md:h-11" asChild>
          <a href="/api/addon/download" download>
            <Download /> Get the addon
          </a>
        </Button>
        <Link to="/help/addon#install" className="text-table font-medium text-accent-ink hover:underline max-md:py-2.5">
          More in the help
        </Link>
      </div>
    </>
  )
}
