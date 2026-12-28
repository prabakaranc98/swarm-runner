import { LoadingState } from "@/components/lab/states";

export default function Loading() {
  return (
    <div className="mx-auto w-full max-w-7xl px-4 py-8">
      <LoadingState label="Loading the lab…" />
    </div>
  );
}
