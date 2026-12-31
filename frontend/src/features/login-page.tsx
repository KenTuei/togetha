"use client";

import Link from "next/link";
import { useRouter, useSearchParams } from "next/navigation";
import { useEffect, useState, type FormEvent } from "react";
import { CalendarHeart, CheckCircle2, Eye, EyeOff, Sparkles } from "lucide-react";
import { useAuth } from "@/components/auth-provider";
import { SectionHeading } from "@/components/event-ui";

export function LoginPage() {
  const router = useRouter();
  const searchParams = useSearchParams();
  const { user, signIn, register } = useAuth();
  const [isRegister, setIsRegister] = useState(false);
  const [name, setName] = useState("");
  const [email, setEmail] = useState("");
  const [password, setPassword] = useState("");
  const [showPassword, setShowPassword] = useState(false);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const next = searchParams?.get("next") ?? "/";

  useEffect(() => {
    if (user) router.replace(next.startsWith("/") && !next.startsWith("//") ? next : "/");
  }, [next, router, user]);

  const submit = async (event: FormEvent<HTMLFormElement>) => {
    event.preventDefault();
    setBusy(true);
    setError(null);
    try {
      if (isRegister) await register(name, email, password);
      else await signIn(email, password);
      router.push(next.startsWith("/") && !next.startsWith("//") ? next : "/");
    } catch (cause) {
      setError(cause instanceof Error ? cause.message : "We couldn’t complete that request.");
    } finally {
      setBusy(false);
    }
  };

  return (
    <div className="page-stack auth-page">
      <div className="auth-intro">
        <span className="brand-mark"><CalendarHeart size={24} /></span>
        <p className="eyebrow">A little more together</p>
        <SectionHeading title={isRegister ? "Make room for good plans." : "Welcome back."} description={isRegister ? "Create an account and start bringing your people together." : "Sign in to see your plans and invitations."} />
      </div>
      <form className="panel auth-form" onSubmit={(event) => void submit(event)}>
        {error && <div className="alert alert-error" role="alert">{error}</div>}
        {isRegister && <label className="field"><span>Your name</span><input autoComplete="name" maxLength={120} onChange={(event) => setName(event.target.value)} required value={name} /></label>}
        <label className="field"><span>Email address</span><input autoComplete="email" onChange={(event) => setEmail(event.target.value)} required type="email" value={email} /></label>
        <label className="field"><span>Password {isRegister && <small>At least 12 characters, with a letter and number</small>}</span><span className="password-field"><input autoComplete={isRegister ? "new-password" : "current-password"} minLength={isRegister ? 12 : undefined} onChange={(event) => setPassword(event.target.value)} required type={showPassword ? "text" : "password"} value={password} /><button aria-label={showPassword ? "Hide password" : "Show password"} onClick={() => setShowPassword((shown) => !shown)} type="button">{showPassword ? <EyeOff size={17} /> : <Eye size={17} />}</button></span></label>
        {isRegister && <p className="inline-note"><CheckCircle2 size={15} />Your password stays private and is sent only to Togetha.</p>}
        <button className="button button-full" disabled={busy} type="submit">{busy ? "One moment…" : isRegister ? "Create my account" : "Sign in"}<Sparkles size={16} /></button>
        <p className="auth-switch">{isRegister ? "Already have an account?" : "New to Togetha?"}{" "}<button className="text-button" onClick={() => { setIsRegister((value) => !value); setError(null); }} type="button">{isRegister ? "Sign in" : "Create an account"}</button></p>
      </form>
      <p className="auth-footnote">Your refresh token is kept only for this browser session.</p>
      <Link className="back-link" href="/">Return to Togetha</Link>
    </div>
  );
}
