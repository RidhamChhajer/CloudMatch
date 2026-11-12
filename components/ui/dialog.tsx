"use client";
import {Dialog} from "radix-ui";
import {Button} from "./button";

export type Confirmation = {title: string; description: string; action: string; danger?: boolean; run: () => Promise<void>};

export function ConfirmDialog({value, busy, error, onClose, onConfirm}: {value: Confirmation | null; busy: boolean; error?: string; onClose: () => void; onConfirm: () => void}) {
  return <Dialog.Root open={!!value} onOpenChange={open => {if (!open && !busy) onClose();}}><Dialog.Portal>
    <Dialog.Overlay className="dialog-overlay"/>
    <Dialog.Content className="dialog-content" onEscapeKeyDown={event => {if (busy) event.preventDefault();}}>
      <Dialog.Title>{value?.title}</Dialog.Title><Dialog.Description>{value?.description}</Dialog.Description>
      {error && <p className="feedback error" role="alert">{error}</p>}
      <div className="dialog-actions"><Button variant="outline" disabled={busy} onClick={onClose}>Go back</Button>
        <Button variant={value?.danger ? "destructive" : "default"} disabled={busy} onClick={onConfirm}>{busy ? "Working…" : value?.action}</Button></div>
    </Dialog.Content>
  </Dialog.Portal></Dialog.Root>;
}
