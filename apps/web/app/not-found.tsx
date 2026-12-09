import Link from "next/link";

export default function NotFound() {
  return (
    <div className="flex min-h-dvh flex-col items-center justify-center gap-3 p-6 text-center">
      <p className="num text-2xl font-semibold text-primary-text">404</p>
      <h1 className="text-lg font-semibold">Page not found</h1>
      <Link href="/dashboard" className="text-primary-text underline">
        Go to the dashboard
      </Link>
    </div>
  );
}
