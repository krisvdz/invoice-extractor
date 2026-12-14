import { useRef, useState } from 'react'
import { validateFile } from '../lib/files'

interface Props {
  onFiles: (files: File[]) => void
  busy?: boolean
}

export default function UploadBox({ onFiles, busy }: Props) {
  const inputRef = useRef<HTMLInputElement>(null)
  const [dragging, setDragging] = useState(false)
  const [errors, setErrors] = useState<string[]>([])

  function handle(list: FileList | null) {
    if (!list) return
    const files = Array.from(list)
    const problems = files.map(validateFile).filter((e): e is string => e !== null)
    setErrors(problems)
    const valid = files.filter((f) => validateFile(f) === null)
    if (valid.length > 0) onFiles(valid)
  }

  return (
    <section>
      <div
        className={`dropzone${dragging ? ' dragging' : ''}`}
        onDragOver={(e) => {
          e.preventDefault()
          setDragging(true)
        }}
        onDragLeave={() => setDragging(false)}
        onDrop={(e) => {
          e.preventDefault()
          setDragging(false)
          handle(e.dataTransfer.files)
        }}
      >
        <p>
          <strong>Arrasta faturas para aqui</strong> ou
        </p>
        <button type="button" className="btn" disabled={busy} onClick={() => inputRef.current?.click()}>
          {busy ? 'A enviar…' : 'Escolher ficheiros'}
        </button>
        <p className="hint">PDF, PNG ou JPEG, até 10 MB cada</p>
        <input
          ref={inputRef}
          type="file"
          hidden
          multiple
          accept="application/pdf,image/png,image/jpeg"
          aria-label="Ficheiros de faturas"
          onChange={(e) => {
            handle(e.target.files)
            e.target.value = ''
          }}
        />
      </div>
      {errors.length > 0 && (
        <ul className="errors" role="alert">
          {errors.map((error) => (
            <li key={error}>{error}</li>
          ))}
        </ul>
      )}
    </section>
  )
}
