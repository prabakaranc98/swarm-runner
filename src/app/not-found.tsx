import Link from "next/link";
import { EmptyState } from "@/components/lab/states";

export default function NotFound() {
  return (
    <div className="mx-auto flex w-full max-w-3xl flex-col gap-4 px-4 py-10">
      <EmptyState
        title="Page not found"
        detail="That lab route does not exist. Return to configure a run."
      />
      <Link href="/" className="text-sm font-medium hover:underline">
        Back to the lab
      </Link>
    </div>
  );
}
