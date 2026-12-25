"use client";

import React, { useState } from "react";
import { getTeamBrand, getTeamLogoUrl } from "@/lib/nbaTeams";

interface TeamLogoProps {
  teamId: number;
  tricode: string;
  size?: "xs" | "sm" | "md" | "lg";
  className?: string;
}

const SIZE_MAP = {
  xs: "h-5 w-5 text-[9px]",
  sm: "h-6 w-6 text-[10px]",
  md: "h-8 w-8 text-[11px]",
  lg: "h-11 w-11 text-xs",
};

export function TeamLogo({
  teamId,
  tricode,
  size = "sm",
  className = "",
}: TeamLogoProps) {
  const [failed, setFailed] = useState(false);
  const brand = getTeamBrand(tricode);

  if (failed || !teamId) {
    return (
      <span
        className={`inline-flex shrink-0 items-center justify-center rounded-md font-mono font-bold ${SIZE_MAP[size]} ${className}`}
        style={{ backgroundColor: brand.primary, color: brand.inkOnPrimary }}
      >
        {tricode}
      </span>
    );
  }

  return (
    /* eslint-disable-next-line @next/next/no-img-element */
    <img
      src={getTeamLogoUrl(teamId)}
      alt={`${tricode} logo`}
      onError={() => setFailed(true)}
      className={`shrink-0 object-contain ${SIZE_MAP[size]} ${className}`}
    />
  );
}
