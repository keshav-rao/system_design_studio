import { useEffect, useRef, type ReactNode } from 'react'

function Dialog({ title, text, onCancel, children }: { title: string; text: string; onCancel: () => void; children: ReactNode }) {
  const box = useRef<HTMLDivElement>(null)
  useEffect(() => { box.current?.querySelector('button')?.focus() }, [])
  return <div className="modal-backdrop" onClick={onCancel} onKeyDown={e => { if (e.key === 'Escape') onCancel() }}>
    <div ref={box} className="import-modal" role="dialog" aria-modal="true" aria-label={title} onClick={e => e.stopPropagation()}>
      <h2>{title}</h2><p>{text}</p><div className="dialog-actions">{children}</div>
    </div>
  </div>
}

type Unsaved = { name: string; busy: boolean; onSave: () => void; onDiscard: () => void; onCancel: () => void }
export const UnsavedDialog = ({ name, busy, onSave, onDiscard, onCancel }: Unsaved) =>
  <Dialog title="Save your changes?" text={`“${name}” has changes that are not saved to My projects. Opening something else replaces it.`} onCancel={onCancel}>
    <button className="button button-primary" disabled={busy} onClick={onSave}>{busy ? 'Saving…' : 'Save and continue'}</button>
    <button className="button button-secondary" disabled={busy} onClick={onDiscard}>Discard changes</button>
    <button className="button button-secondary" disabled={busy} onClick={onCancel}>Cancel</button>
  </Dialog>

type Delete = { name: string; updated: string; contents: string; open: boolean; busy: boolean; error: string; onDelete: () => void; onCancel: () => void }
/** Cancel comes first so that it has the focus: Enter alone can never delete. */
export const DeleteDialog = ({ name, updated, contents, open, busy, error, onDelete, onCancel }: Delete) =>
  <Dialog title="Delete this project?" text={`“${name}” (last updated ${updated}) will be permanently deleted${contents ? `, including its ${contents}` : ''}. This cannot be undone.${open ? ' It is open now: what is on the canvas stays there, but unsaved.' : ''}`} onCancel={busy ? () => undefined : onCancel}>
    {error && <p className="dialog-error" role="alert">{error}</p>}
    <button className="button button-secondary" disabled={busy} onClick={onCancel}>Cancel</button>
    <button className="button button-danger" disabled={busy} onClick={onDelete}>{busy ? 'Deleting…' : 'Delete permanently'}</button>
  </Dialog>

type Conflict = { busy: boolean; onCopy: () => void; onLatest: () => void; onCancel: () => void }
export const ConflictDialog = ({ busy, onCopy, onLatest, onCancel }: Conflict) =>
  <Dialog title="This project changed elsewhere" text="It was saved from another tab or window after you opened it. Nothing has been overwritten." onCancel={onCancel}>
    <button className="button button-primary" disabled={busy} onClick={onCopy}>Save mine as a copy</button>
    <button className="button button-secondary" disabled={busy} onClick={onLatest}>Discard mine, open latest</button>
    <button className="button button-secondary" disabled={busy} onClick={onCancel}>Cancel</button>
  </Dialog>
