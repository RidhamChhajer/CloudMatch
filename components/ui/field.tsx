"use client";
import {useState, type ReactNode, type InputHTMLAttributes} from "react";
import {Eye, EyeOff} from "lucide-react";
import {Button} from "./button";
import {Select as SelectRoot, SelectContent, SelectItem, SelectTrigger, SelectValue} from "./select";

export function Field({id, label, help, error, children}: {id: string; label: string; help?: string; error?: string; children: ReactNode}) {
  return <div className="field"><label htmlFor={id}>{label}</label>{children}
    {help && <small id={`${id}-help`}>{help}</small>}
    {error && <small className="field-error" id={`${id}-error`}>{error}</small>}
  </div>;
}

export function Choice({id, label, value, options, onChange}: {id: string; label: string; value: string; options: {value: string; label: string}[]; onChange: (value: string) => void}) {
  return <Field id={id} label={label}><SelectRoot value={value} onValueChange={onChange}>
    <SelectTrigger id={id} className="choice"><SelectValue/></SelectTrigger><SelectContent>{options.map(option => <SelectItem key={option.value} value={option.value}>{option.label}</SelectItem>)}</SelectContent>
  </SelectRoot></Field>;
}

export function SecretInput(props: InputHTMLAttributes<HTMLInputElement>) {
  const [visible, setVisible] = useState(false);
  return <div className="secret-field"><input {...props} type={visible ? "text" : "password"} autoComplete="off"/><Button type="button" variant="ghost" size="icon" aria-label={`${visible ? "Hide" : "Show"} ${props["aria-label"] || props.id || "secret"}`} onClick={() => setVisible(value => !value)}>{visible ? <EyeOff size={16}/> : <Eye size={16}/>}</Button></div>;
}
