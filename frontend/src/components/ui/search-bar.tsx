"use client";

import { useId } from "react";
import { Command, Search } from "lucide-react";

type SearchBarProps = {
  value?: string;
  onChange?: (value: string) => void;
  placeholder?: string;
  label?: string;
  className?: string;
};

export function SearchBar({ value, onChange, placeholder = "Search anything...", label = "Search", className = "" }: SearchBarProps) {
  const inputId = useId();
  return (
    <div className={`search-bar ${className}`}>
      <label className="sr-only" htmlFor={inputId}>{label}</label>
      <Search size={16} aria-hidden="true" />
      <input id={inputId} type="search" value={value} onChange={onChange ? (event) => onChange(event.target.value) : undefined} placeholder={placeholder} readOnly={!onChange} />
      <kbd><Command size={11} aria-hidden="true" /> K</kbd>
    </div>
  );
}
