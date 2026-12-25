import { AlertTriangle, Check, FileUp, Info } from 'lucide-react'
import { useEffect, useEffectEvent, useRef, useState } from 'react'
import { Path } from '@/components/addon/parts'
import { Button } from '@/components/ui/button'
import { type AddonUpload, api, ApiError } from '@/lib/api'
import { FILE_FOLDER, FILE_NAME, isDown, MAX_FILE, sentence, uploadTexts } from '@/lib/addonImport'
import { useAddonWrite } from '@/lib/queries'
import { cn } from '@/lib/utils'

/** What came of one file. `wrong`: it is another file, so the page says which one to take. */
interface Result {
  name: string
  texts: { text: string; warn?: true }[]
  failed?: true
  wrong?: boolean
}

const tooLarge = (name: string): Result => ({ name, texts: [{ text: "This file is too large to be the addon's saved file." }], failed: true, wrong: true })

function failure(name: string, e: unknown): Result {
  // The browser does not send a file that the game has written again since it was picked.
  if (!(e instanceof ApiError) || isDown(e)) return { name, texts: [{ text: 'The file could not be sent. Choose it again.' }], failed: true }
  // The proxy refuses a large file without a text.
  if (e.status === 413) return tooLarge(name)
  return { name, texts: [{ text: sentence(e.message) }], failed: true, wrong: e.status === 400 && name !== FILE_NAME }
}

/** Takes the addon's saved file: dropped anywhere on the page, or picked. */
export function SavedFile({
  main,
  onStart,
}: {
  /** Nothing else is to be done, so this is the page's main button. */
  main: boolean
  onStart: () => void
}) {
  const input = useRef<HTMLInputElement>(null)
  const [reading, setReading] = useState(false)
  const [results, setResults] = useState<Result[]>([])
  const [over, setOver] = useState(false)
  const upload = useAddonWrite((file: File) => api<AddonUpload>('/addon/upload', { method: 'POST', headers: { 'Content-Type': 'application/octet-stream' }, body: file }))

  const send = async (files: File[]) => {
    if (reading || !files.length) return
    onStart()
    setReading(true)
    setResults([])
    for (const file of files) {
      const { name } = file
      const result =
        file.size > MAX_FILE
          ? tooLarge(name)
          : await upload.mutateAsync(file).then(
              (u): Result => ({ name, texts: uploadTexts(u) }),
              (e) => failure(name, e),
            )
      setResults((before) => [...before, result])
    }
    setReading(false)
  }

  // Without this, a file dropped beside the box would replace the page in the browser.
  const drop = useEffectEvent((files: File[]) => void send(files))
  useEffect(() => {
    const dragged = (e: DragEvent) => e.dataTransfer?.types.includes('Files')
    const onOver = (e: DragEvent) => {
      if (!dragged(e)) return
      e.preventDefault()
      setOver(true)
    }
    const onLeave = (e: DragEvent) => {
      if (e.relatedTarget == null) setOver(false)
    }
    const onDrop = (e: DragEvent) => {
      if (!dragged(e)) return
      e.preventDefault()
      setOver(false)
      drop([...(e.dataTransfer?.files ?? [])])
    }
    window.addEventListener('dragover', onOver)
    window.addEventListener('dragleave', onLeave)
    window.addEventListener('drop', onDrop)
    return () => {
      window.removeEventListener('dragover', onOver)
      window.removeEventListener('dragleave', onLeave)
      window.removeEventListener('drop', onDrop)
    }
  }, [])

  const letGo = over && !reading // one that comes in between is not taken
  const done = results.filter((r) => !r.failed)
  const failed = results.filter((r) => r.failed)
  return (
    <div className={cn('rounded-lg px-3 py-4 transition-colors duration-150 md:px-4', letGo && 'bg-accent-soft')}>
      <div className="grid grid-cols-[1fr_auto] items-center gap-x-4 gap-y-1 md:grid-cols-[auto_1fr_auto]">
        <span className="row-span-2 grid size-11 place-items-center rounded-lg bg-accent-soft text-accent-ink max-md:hidden">
          <FileUp className="size-5" aria-hidden />
        </span>
        <h2 className="text-h2">
          {letGo ? (
            'Let go to read the file'
          ) : (
            <>
              <span className="md:hidden">The addon's saved file</span>
              <span className="max-md:hidden">Drop the addon's saved file here</span>
            </>
          )}
        </h2>
        <input
          ref={input}
          type="file"
          multiple
          className="sr-only"
          tabIndex={-1}
          aria-label="Saved file of the addon"
          onChange={(e) => {
            const files = [...(e.target.files ?? [])]
            // Else the same file, written again by the game, could not be picked a second time.
            e.target.value = ''
            void send(files)
          }}
        />
        <Button variant={main ? 'default' : 'secondary'} className="max-md:h-11 md:row-span-2" disabled={reading} onClick={() => input.current?.click()}>
          {reading ? 'Reading…' : 'Choose file'}
        </Button>
        <p className="text-label text-muted select-all max-md:col-span-2">
          <Path of={`${FILE_FOLDER}/`} />
          <b className="font-medium text-text">{FILE_NAME}</b>
        </p>
      </div>
      <div role="status" data-testid="upload-result">
        {done.map((r, i) => (
          <Outcome key={i} result={r} named={results.length > 1} />
        ))}
      </div>
      <div role="alert" data-testid="upload-error">
        {failed.map((r, i) => (
          <Outcome key={i} result={r} named />
        ))}
        {failed.some((r) => r.wrong) && <p className="mt-1 text-table text-muted">Take the file {FILE_NAME} from the folder above.</p>}
      </div>
    </div>
  )
}

function Outcome({ result: { name, texts, failed }, named }: { result: Result; named: boolean }) {
  return (
    <div className="mt-4 flex flex-col gap-1 text-table">
      {named && <p className="font-medium [overflow-wrap:anywhere]">{name}</p>}
      {texts.map(({ text, warn }, i) => {
        // The first one says what has arrived; the others are remarks.
        const Icon = failed || warn ? AlertTriangle : i ? Info : Check
        return (
          <p key={text} className={cn('flex items-start gap-2', failed ? 'text-neg' : warn ? 'text-warn' : 'text-muted')}>
            <Icon className={cn('mt-0.5 size-4 shrink-0', !failed && !warn && (i ? 'text-faint' : 'text-pos'))} aria-hidden />
            {text}
          </p>
        )
      })}
    </div>
  )
}
