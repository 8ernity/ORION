"use client";

import React, { useState } from "react";
import { User as UserIcon } from "lucide-react";

interface UserAvatarProps {
  src?: string | null;
  displayName?: string | null;
  fallbackIconWhenSignedOut?: boolean;
  isSignedIn?: boolean;
}

export function UserAvatar({
  src,
  displayName,
  fallbackIconWhenSignedOut = false,
  isSignedIn = true,
}: UserAvatarProps) {
  const [failedUrl, setFailedUrl] = useState<string | null>(null);
  const trimmed = src?.trim() || "";
  const canRenderImage = Boolean(
    trimmed &&
      failedUrl !== trimmed &&
      (trimmed.startsWith("https://") ||
        trimmed.startsWith("http://") ||
        trimmed.startsWith("data:image/"))
  );

  if (canRenderImage) {
    return (
      // eslint-disable-next-line @next/next/no-img-element
      <img
        src={trimmed}
        alt={displayName || "User avatar"}
        referrerPolicy="no-referrer"
        onError={() => setFailedUrl(trimmed)}
        className="h-full w-full object-cover"
      />
    );
  }

  if (!isSignedIn && fallbackIconWhenSignedOut) {
    return <UserIcon className="h-3.5 w-3.5 text-[#949494]" />;
  }

  return <>{(displayName || "OR").slice(0, 2).toUpperCase()}</>;
}
