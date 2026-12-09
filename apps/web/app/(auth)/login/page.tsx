"use client";

import { zodResolver } from "@hookform/resolvers/zod";
import { FlaskConical } from "lucide-react";
import Link from "next/link";
import { useRouter, useSearchParams } from "next/navigation";
import { Suspense, useEffect, useState } from "react";
import { useForm } from "react-hook-form";
import { z } from "zod";
import { Button } from "@/components/ui/button";
import { Field, Input } from "@/components/ui/input";
import { Checkbox } from "@/components/ui/primitives";
import { useAuth } from "@/lib/auth";
import { errMsg } from "@/lib/hooks";

const schema = z.object({
  email: z.string().email("Enter a valid e-mail"),
  password: z.string().min(1, "Enter your password"),
  remember: z.boolean(),
});
type Form = z.infer<typeof schema>;

function LoginForm() {
  const { login, status } = useAuth();
  const router = useRouter();
  const params = useSearchParams();
  const next = params.get("next") || "/dashboard";
  const [error, setError] = useState<string | null>(null);
  // The demo-account hint is only shown on a local machine, never on the live server.
  const [isLocal, setIsLocal] = useState(false);
  useEffect(() => setIsLocal(["localhost", "127.0.0.1"].includes(window.location.hostname)), []);
  const { register, handleSubmit, formState, setValue, watch } = useForm<Form>({
    resolver: zodResolver(schema),
    defaultValues: { email: "", password: "", remember: true },
  });

  useEffect(() => {
    if (status === "authenticated") router.replace(next);
  }, [status, router, next]);

  const onSubmit = handleSubmit(async (v) => {
    setError(null);
    try {
      await login(v.email, v.password, v.remember);
      router.replace(next.startsWith("/") ? next : "/dashboard");
    } catch (e) {
      setError(errMsg(e));
    }
  });

  return (
    <div className="w-full max-w-sm">
      <h1 className="text-xl font-semibold tracking-tight">Sign in</h1>
      <p className="mt-1 text-base text-muted-foreground">Welcome back. Sign in with your work e-mail.</p>
      <form onSubmit={onSubmit} className="mt-8 flex flex-col gap-4" noValidate>
        <Field label="E-mail" htmlFor="email" error={formState.errors.email?.message}>
          <Input id="email" type="email" autoComplete="email" autoFocus aria-invalid={!!formState.errors.email} {...register("email")} />
        </Field>
        <Field label="Password" htmlFor="password" error={formState.errors.password?.message}>
          <Input id="password" type="password" autoComplete="current-password" aria-invalid={!!formState.errors.password} {...register("password")} />
        </Field>
        <div className="flex items-center justify-between">
          <label className="flex items-center gap-2 text-sm">
            <Checkbox checked={watch("remember")} onCheckedChange={(c) => setValue("remember", c === true)} aria-label="Remember me" />
            Remember me
          </label>
          <Link href="/forgot-password" className="text-sm font-medium text-primary-text hover:underline">
            Forgot password?
          </Link>
        </div>
        {error && (
          <p role="alert" className="rounded-[var(--radius-input)] bg-danger-soft px-3 py-2 text-sm text-danger-text">
            {error}
          </p>
        )}
        <Button type="submit" variant="primary" size="lg" loading={formState.isSubmitting}>
          Sign in
        </Button>
      </form>
      {isLocal && (
      <div className="mt-8 rounded-[var(--radius-card)] border border-dashed border-border bg-card p-3 text-sm">
        <p className="flex items-center gap-1.5 font-medium">
          <FlaskConical className="size-4 text-warning-text" aria-hidden /> Demo accounts (local only)
        </p>
        <p className="mt-1 text-muted-foreground">
          <span className="font-mono">admin@enertech.demo</span>, <span className="font-mono">manager@…</span>,{" "}
          <span className="font-mono">analyst@…</span> — password <span className="font-mono">Demo@12345</span>
        </p>
      </div>
      )}
    </div>
  );
}

export default function LoginPage() {
  return (
    <Suspense>
      <LoginForm />
    </Suspense>
  );
}
