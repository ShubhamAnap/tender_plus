"use client";

import { ErrorState } from "@/components/ui/states";
import { Card } from "@/components/ui/primitives";

/** Error boundary for every app page, with "Retry". */
export default function AppError({ error, reset }: { error: Error; reset: () => void }) {
  return (
    <Card className="mx-auto mt-10 max-w-lg">
      <ErrorState error={error} onRetry={reset} />
    </Card>
  );
}
