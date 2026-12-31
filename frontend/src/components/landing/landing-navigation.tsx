"use client";

import { useEffect, useState } from "react";
import Link from "next/link";
import { ArrowUpRight, Menu, X } from "lucide-react";

const links = [
  { label: "Product", href: "#product" },
  { label: "How it works", href: "#workflow" },
  { label: "Features", href: "#features" },
  { label: "About", href: "#about" },
];

export function LandingNavigation() {
  const [scrolled, setScrolled] = useState(false);
  const [menuOpen, setMenuOpen] = useState(false);

  useEffect(() => {
    const onScroll = () => setScrolled(window.scrollY > 16);
    onScroll();
    window.addEventListener("scroll", onScroll, { passive: true });
    return () => window.removeEventListener("scroll", onScroll);
  }, []);

  return (
    <header className={`landing-nav${scrolled ? " landing-nav-scrolled" : ""}`}>
      <div className="landing-nav-inner">
        <Link className="landing-brand" href="/" aria-label="SpendWise AI home">
          <span className="landing-brand-mark" aria-hidden="true"><i /><i /><i /></span>
          <span>SpendWise<span className="landing-brand-ai">.AI</span></span>
        </Link>
        <nav className={`landing-nav-links${menuOpen ? " landing-nav-links-open" : ""}`} aria-label="Landing page">
          {links.map((link) => <a key={link.href} href={link.href} onClick={() => setMenuOpen(false)}>{link.label}</a>)}
          <Link className="landing-mobile-signin" href="/dashboard" onClick={() => setMenuOpen(false)}>Sign in <ArrowUpRight size={15} /></Link>
        </nav>
        <div className="landing-nav-actions">
          <Link className="landing-signin" href="/dashboard">Sign in</Link>
          <Link className="landing-button landing-button-small" href="/dashboard">Get started <ArrowUpRight size={15} /></Link>
        </div>
        <button className="landing-menu-toggle" type="button" aria-label={menuOpen ? "Close menu" : "Open menu"} aria-expanded={menuOpen} onClick={() => setMenuOpen((value) => !value)}>
          {menuOpen ? <X size={20} /> : <Menu size={20} />}
        </button>
      </div>
    </header>
  );
}
