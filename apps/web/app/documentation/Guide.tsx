"use client";
import { useEffect, useRef, useState, type ReactNode } from "react";
import {
  Plane,
  Search,
  X,
  Menu,
  ChevronDown,
  ChevronUp,
  ArrowLeft,
  ArrowRight,
} from "lucide-react";
import FlightStrip from "./FlightStrip";
import Flow from "./Flow";
import "./guide.css";

export type Chapter = {
  name: string;
  title: string;
  description: string;
  url: string;
  sections: { title: string; id: string; text: string }[];
};

const fold = (s: string) =>
  s
    .toLowerCase()
    .normalize("NFD")
    .replace(/[\u0300-\u036f]/g, "");
export default function Guide({
  chapters,
  index,
  children,
  offline = false,
}: {
  chapters: Chapter[];
  index: number;
  children: ReactNode;
  offline?: boolean;
}) {
  const page = chapters[index];
  const dialog = useRef<HTMLDialogElement>(null);
  const root = useRef<HTMLElement>(null);
  const [query, search] = useState("");
  const [expanded, expand] = useState(true);
  const [active, setActive] = useState("");
  const [menu, setMenu] = useState(false);
  const url = (p: Chapter, id = "") =>
    offline
      ? "#" + p.name + (id ? "/" + id : "")
      : p.url + (id ? "#" + id : "");
  const terms = fold(query.trim()).split(/\s+/);
  const matches = chapters.flatMap((p) =>
    p.sections
      .filter((s) =>
        terms.every((t) => fold(p.title + " " + s.text).includes(t)),
      )
      .map((s) => ({ p, s })),
  );
  function openSearch() {
    search("");
    setMenu(false);
    dialog.current?.showModal();
    dialog.current?.querySelector("input")?.focus();
  }
  useEffect(() => {
    const el = root.current!;
    function key(e: KeyboardEvent) {
      if ((e.ctrlKey || e.metaKey) && e.key.toLowerCase() === "k") {
        e.preventDefault();
        openSearch();
      }
      if (e.key === "Escape") setMenu(false);
    }
    function scroll() {
      let current = "";
      el.querySelectorAll("h2").forEach((h) => {
        if (h.getBoundingClientRect().top < 140) current = h.id;
      });
      setActive(current);
    }
    function jump() {
      const hash = decodeURIComponent(location.hash.slice(1));
      const id = offline ? hash.split("/")[1] : hash;
      if (id) document.getElementById(id)?.scrollIntoView();
      else el.scrollTop = 0;
      scroll();
    }
    const cleanups = Array.from(el.querySelectorAll("pre")).map((pre) => {
      const button = document.createElement("button");
      button.className = "dgCopy";
      button.textContent = "Copier";
      let timer: number;
      button.onclick = async () => {
        const code = pre.querySelector("code")!;
        try {
          await navigator.clipboard.writeText(code.textContent || "");
          button.textContent = "Copié";
        } catch {
          const range = document.createRange();
          range.selectNodeContents(code);
          const selection = getSelection();
          selection?.removeAllRanges();
          selection?.addRange(range);
          button.textContent = "Texte sélectionné";
        }
        clearTimeout(timer);
        timer = window.setTimeout(() => (button.textContent = "Copier"), 2200);
      };
      pre.before(button);
      return () => {
        clearTimeout(timer);
        button.remove();
      };
    });
    const frame = requestAnimationFrame(jump);
    window.addEventListener("keydown", key);
    window.addEventListener("hashchange", jump);
    el.addEventListener("scroll", scroll);
    return () => {
      cancelAnimationFrame(frame);
      cleanups.forEach((fn) => fn());
      window.removeEventListener("keydown", key);
      window.removeEventListener("hashchange", jump);
      el.removeEventListener("scroll", scroll);
    };
  }, [offline]);
  const toc = page.sections.map((s) => (
    <a
      key={s.id}
      data-current={active === s.id}
      href={url(page, s.id)}
      onClick={() => setMenu(false)}
    >
      {s.title}
    </a>
  ));
  return (
    <main className="dg" ref={root}>
      <header>
        <div>
          <button
            className="dgMobile"
            aria-label="Sommaire"
            aria-expanded={menu}
            onClick={() => setMenu(!menu)}
          >
            {menu ? <X /> : <Menu />}
          </button>
          <a className="dgBrand" href={offline ? "#start" : "/"}>
            <Plane aria-hidden="true" />
            DST Airlines
          </a>
          <span>Documentation</span>
          <button
            className="dgSearch"
            onClick={openSearch}
            aria-label="Rechercher dans le guide"
          >
            <Search size={18} />
            <span>Rechercher</span>
            <kbd>Ctrl K</kbd>
          </button>
        </div>
      </header>
      <div className="dgGrid">
        <nav aria-label="Chapitres" data-open={menu}>
          {chapters.map((p, n) => {
            return (
              <div key={p.name}>
                {(n === 0 || n === 2) && (
                  <b>{n === 0 ? "Découvrir" : "Pipeline CDG"}</b>
                )}
                <a
                  href={url(p)}
                  onClick={() => {
                    setMenu(false);
                    if (n === index) root.current?.scrollTo(0, 0);
                  }}
                  aria-current={index === n ? "page" : undefined}
                >
                  <em>{n < 2 ? "0" + (n + 1) : "P" + (n - 2)}</em>
                  {p.title}
                </a>
              </div>
            );
          })}
          <div className="dgContents">
            <b>Sur cette page</b>
            {toc}
          </div>
        </nav>
        <article>
          <div className="dgCrumb">
            Paris-CDG <span>/</span> Guide des données 2026
          </div>
          <h1>{page.title}</h1>
          <p className="dgLead">{page.description}</p>
          <FlightStrip />
          <button
            className="dgSwitch"
            aria-expanded={expanded}
            onClick={() => expand(!expanded)}
          >
            {expanded ? "Replier le schéma" : "Afficher le schéma"}
            {expanded ? <ChevronUp size={16} /> : <ChevronDown size={16} />}
          </button>
          {expanded && <Flow name={page.name} />}
          <div className="dgBody">{children}</div>
          <footer>
            {index > 0 && (
              <a href={url(chapters[index - 1])}>
                <ArrowLeft size={17} />
                {chapters[index - 1].title}
              </a>
            )}
            <a href={url(chapters[(index + 1) % chapters.length])}>
              {index === 5 ? "Début du guide" : chapters[index + 1].title}
              <ArrowRight size={17} />
            </a>
          </footer>
        </article>
      </div>
      <dialog
        ref={dialog}
        aria-label="Recherche"
        onClick={(e) => {
          if (e.target === dialog.current) dialog.current.close();
        }}
      >
        <div>
          <label>
            <Search />
            <input
              placeholder="Vol, MLflow, retard…"
              aria-label="Rechercher"
              value={query}
              onChange={(e) => search(e.target.value)}
              onKeyDown={(e) => {
                if (e.key === "Enter")
                  dialog.current?.querySelector("a")?.click();
              }}
            />
            <button aria-label="Fermer" onClick={() => dialog.current?.close()}>
              <X />
            </button>
          </label>
          <div className="dgResults">
            <p role="status">
              {matches.length
                ? matches.length + " sections"
                : "Aucun résultat. Essaie « météo » ou « retard »."}
            </p>
            {matches.map(({ p, s }) => (
              <a
                key={p.name + s.id}
                href={url(p, s.id)}
                onClick={() => dialog.current?.close()}
              >
                <span>{p.title}</span>
                {s.title}
              </a>
            ))}
          </div>
        </div>
      </dialog>
    </main>
  );
}
