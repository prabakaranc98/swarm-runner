"use client";

import { ErrorState } from "@/components/lab/states";

export default function ErrorPage({
  error,
  reset,
}: {
  error: Error & { digest?: string };
  reset: () => void;
}) {
  return (
    <div className="mx-auto w-full max-w-3xl px-4 py-10">
      <ErrorState
        title="The lab hit an error"
        detail={error.message || "Something went wrong while rendering this page."}
        onRetry={reset}
      />
    </div>
  );
}
