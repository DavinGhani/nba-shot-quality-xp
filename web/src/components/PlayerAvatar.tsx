"use client";

import React, { useState } from "react";
import { getPlayerHeadshotUrl, getPlayerInitials, getTeamBrand } from "@/lib/nbaTeams";

interface PlayerAvatarProps {
  playerId: number;
  playerName: string;
  teamTricode: string;
  size?: "sm" | "md" | "lg";
}

const SIZE_CLASSES = {
  sm: "h-9 w-9 text-xs",
  md: "h-12 w-12 text-sm",
  lg: "h-16 w-16 text-base",
};

export function PlayerAvatar({
  playerId,
  playerName,
  teamTricode,
  size = "md",
}: PlayerAvatarProps) {
  const [imgFailed, setImgFailed] = useState(false);
  const brand = getTeamBrand(teamTricode);

  return (
    <div
      className={`relative shrink-0 overflow-hidden rounded-full border-2 bg-[#F2F0EA] shadow-sm ${SIZE_CLASSES[size]}`}
      style={{ borderColor: brand.primary }}
    >
      {!imgFailed ? (
        /* eslint-disable-next-line @next/next/no-img-element */
        <img
          src={getPlayerHeadshotUrl(playerId)}
          alt={playerName}
          onError={() => setImgFailed(true)}
          className="h-full w-full object-cover object-top"
        />
      ) : (
        <div
          className="flex h-full w-full items-center justify-center font-mono font-bold tracking-tight"
          style={{ backgroundColor: brand.primary, color: brand.inkOnPrimary }}
        >
          {getPlayerInitials(playerName)}
        </div>
      )}
    </div>
  );
}
