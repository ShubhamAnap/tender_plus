"use client";

import { MailCheck } from "lucide-react";
import Link from "next/link";
import { useState } from "react";
import { Button } from "@/components/ui/button";
import { Field, Input } from "@/components/ui/input";
import { api } from "@/lib/api";
import { errMsg } from "@/lib/hooks";

export default function ForgotPasswordPage() {
  const [email, setEmail] = useState("");
  const [sent, setSent] = useState(false);
  const [loading, setLoading] = useState(false);
  const [error, setError] = useState<string | null>(null);

  return (
    <div className="w-full max-w-sm">
      <h1 className="text-xl font-semibold tracking-tight">Reset your password</h1>
      {sent ? (
        <div className="mt-6 rounded-[var(--radius-card)] border border-border bg-card p-4">
          <MailCheck className="size-6 text-success-text" aria-hidden />
          <p className="mt-2 font-medium">Check your inbox</p>
          <p className="mt-1 text-sm text-muted-foreground">If an account exists for {email}, we&apos;ve sent a reset link (valid for 1 hour). In development it lands in Mailpit at localhost:8025.</p>
        </div>
      ) : (
        <form
          className="mt-6 flex flex-col gap-4"
          onSubmit={async (e) => {
            e.preventDefault();
            setLoading(true);
            setError(null);
            try {
              await api.post("/auth/forgot-password", { email });
              setSent(true);
            } catch (err) {
              setError(errMsg(err));
            } finally {
              setLoading(false);
            }
          }}
        >
          <p className="text-base text-muted-foreground">Enter your work e-mail and we&apos;ll send you a reset link.</p>
          <Field label="E-mail" htmlFor="email" error={error ?? undefined}>
            <Input id="email" type="email" required value={email} onChange={(e) => setEmail(e.target.value)} autoComplete="email" />
          </Field>
          <Button type="submit" variant="primary" size="lg" loading={loading}>
            Send reset link
          </Button>
        </form>
      )}
      <Link href="/login" className="mt-6 inline-block text-sm font-medium text-primary-text hover:underline">
        ← Back to sign in
      </Link>
    </div>
  );
}
