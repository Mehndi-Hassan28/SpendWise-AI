"use client";

import { useEffect } from "react";
import { useRouter, useSearchParams } from "next/navigation";
import { LoadingState } from "@/components/ui/loading-state";

export function AIStudioRedirect({ target }: { target: string }) {
  const router = useRouter();
  const searchParams = useSearchParams();

  useEffect(() => {
    const query = searchParams.toString();
    router.replace(query ? `${target}?${query}` : target);
  }, [router, searchParams, target]);

  return (
    <main className="dashboard-content">
      <LoadingState label="Opening AI Studio" rows={2} />
    </main>
  );
}
