import React, { Suspense } from "react";
import { SettingsPage } from "../../components/settings/SettingsPage";

export default function SettingsRoutePage() {
  return (
    <Suspense
      fallback={
        <div
          className="flex h-full w-full items-center justify-center text-sm"
          style={{
            backgroundColor: "var(--orion-bg)",
            color: "var(--orion-text-secondary)",
          }}
        >
          Loading settings...
        </div>
      }
    >
      <SettingsPage />
    </Suspense>
  );
}
