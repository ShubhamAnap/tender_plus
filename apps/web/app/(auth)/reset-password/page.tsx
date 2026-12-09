"use client";

import Link from "next/link";
import { useSearchParams } from "next/navigation";
import { Suspense, useState } from "react";
import { Button } from "@/components/ui/button";
import { Field, Input } from "@/components/ui/input";
import { api } from "@/lib/api";
import { errMsg } from "@/lib/hooks";

function ResetForm() {
  const token = useSearchParams().get("token") ?? "";
  const [pw, setPw] = useState("");
  const [pw2, setPw2] = useState("");
  const [done, setDone] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [loading, setLoading] = useState(false);

  if (done)
    return (
      <div className="w-full max-w-sm">
        <h1 className="text-xl font-semibold">Password updated</h1>
        <Link href="/login" className="mt-4 inline-block font-medium text-primary-text hover:underline">
          Sign in →
        </Link>
      </div>
    );

  return (
    <form
      className="flex w-full max-w-sm flex-col gap-4"
      onSubmit={async (e) => {
        e.preventDefault();
        if (pw !== pw2) return setError("Passwords don't match");
        setLoading(true);
        setError(null);
        try {
          await api.post("/auth/reset-password", { token, new_password: pw });
          setDone(true);
        } catch (err) {
          setError(errMsg(err));
        } finally {
          setLoading(false);
        }
      }}
    >
      <h1 className="text-xl font-semibold tracking-tight">Choose a new password</h1>
      <Field label="New password" htmlFor="pw" hint="At least 8 characters">
        <Input id="pw" type="password" minLength={8} required value={pw} onChange={(e) => setPw(e.target.value)} autoComplete="new-password" />
      </Field>
      <Field label="Repeat password" htmlFor="pw2" error={error ?? undefined}>
        <Input id="pw2" type="password" minLength={8} required value={pw2} onChange={(e) => setPw2(e.target.value)} autoComplete="new-password" />
      </Field>
      <Button type="submit" variant="primary" size="lg" loading={loading} disabled={!token}>
        Update password
      </Button>
    </form>
  );
}

export default function ResetPasswordPage() {
  return (
    <Suspense>
      <ResetForm />
    </Suspense>
  );
}
