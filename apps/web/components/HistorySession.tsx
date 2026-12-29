"use client";

import Link from "next/link";
import { ArrowLeft, ArrowRight, Eye, EyeOff, LogOut } from "lucide-react";
import { useEffect, useRef, useState, type FormEvent } from "react";
import { ApiError, createApi, type Profile } from "../lib/api";
import styles from "./HistorySession.module.css";
import HistoryViews from "./HistoryViews";
import dashboard from "./Dashboard.module.css";

export default function HistorySession() {
  const [ready, setReady] = useState(false);
  const [profile, setProfile] = useState<Profile | null>(null);
  const [notice, setNotice] = useState("");
  const [busy, setBusy] = useState(false);
  const [visible, setVisible] = useState(false);
  const pending = useRef<AbortController | null>(null);
  const [api] = useState(() =>
    createApi(() => {
      setProfile(null);
      setNotice("Session expirée. Reconnectez-vous.");
    }),
  );

  useEffect(() => {
    setReady(true);
    function clearSession() {
      pending.current?.abort();
      pending.current = null;
      api.logout();
      setBusy(false);
      setVisible(false);
      setNotice("");
    }
    window.addEventListener("pagehide", clearSession);
    return () => {
      window.removeEventListener("pagehide", clearSession);
      clearSession();
    };
  }, [api]);

  async function submit(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    if (pending.current) return;
    const form = event.currentTarget;
    const fields = new FormData(form);
    const controller = new AbortController();
    pending.current = controller;
    setBusy(true);
    setVisible(false);
    setNotice("");
    try {
      const user = await api.login(
        String(fields.get("email") ?? ""),
        String(fields.get("password") ?? ""),
        controller.signal,
      );
      if (!controller.signal.aborted) {
        form.reset();
        setProfile(user);
      }
    } catch (error) {
      if (!controller.signal.aborted) {
        setNotice(error instanceof ApiError ? error.message : "Connexion impossible.");
        const password = form.elements.namedItem("password");
        if (password instanceof HTMLInputElement) password.value = "";
      }
    } finally {
      if (pending.current === controller) {
        pending.current = null;
        setBusy(false);
      }
    }
  }

  if (profile) {
    return (
      <main className={styles.screen}>
        <section className={dashboard.workspace} aria-labelledby="history-title">
          <div className={dashboard.account}>
            <Link href="/" onClick={() => api.logout()}>Retour à la démo et déconnexion</Link>
            <span>{profile.email}</span>
            <button onClick={() => {
              api.logout();
              setNotice("Vous êtes déconnecté.");
            }}>
              <LogOut aria-hidden="true" /> Se déconnecter
            </button>
          </div>
          <h1 id="history-title">Paris-CDG · Historique des vols 2026</h1>
          <HistoryViews api={api} />
        </section>
      </main>
    );
  }

  return (
    <main className={styles.screen}>
      <section className={styles.card} aria-labelledby="history-title">
        <div className="brand">
          <img src="/brand.svg" alt="" width="44" height="44" />
          <b>DST</b> Airlines
        </div>
        <p className={styles.label}>Paris-CDG · 2026</p>
        <h1 id="history-title">Historique des vols</h1>
        <form method="post" onSubmit={submit} aria-busy={busy}>
          <p>Connectez-vous pour consulter les données historiques de CDG.</p>
          <label htmlFor="history-email">Adresse e-mail</label>
          <input id="history-email" name="email" autoComplete="username"
            type="email" required disabled={!ready} readOnly={busy} />
          <label htmlFor="history-password">Mot de passe</label>
          <div className={styles.password}>
            <input id="history-password" name="password" autoComplete="current-password"
              type={visible ? "text" : "password"} required minLength={8} disabled={!ready} readOnly={busy} />
            <button type="button" disabled={busy}
              aria-label={visible ? "Masquer le mot de passe" : "Afficher le mot de passe"}
              onClick={() => setVisible((value) => !value)}>
              {visible ? <EyeOff /> : <Eye />}
            </button>
          </div>
          <div role="status" className={styles.notice}>{notice}</div>
          <button type="submit" className={styles.action} disabled={!ready || busy}>
            {busy ? "Connexion en cours…" : "Se connecter"} <ArrowRight aria-hidden="true" />
          </button>
        </form>
        <Link href="/" className={styles.back} onClick={() => api.logout()}>
          <ArrowLeft aria-hidden="true" />
          Retour à la carte de démonstration
        </Link>
      </section>
    </main>
  );
}
