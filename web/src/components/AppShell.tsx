"use client";

import React from "react";
import { MotionConfig } from "framer-motion";
import { AppFooter, AppNavbar } from "./AppNavbar";
import { MetaProvider } from "./MetaContext";

export function AppShell({ children }: { children: React.ReactNode }) {
  return (
    <MotionConfig reducedMotion="user">
      <MetaProvider>
        <AppNavbar />
        <main className="mx-auto w-full max-w-[1380px] flex-1 px-4 py-6 sm:px-6">
          {children}
        </main>
        <AppFooter />
      </MetaProvider>
    </MotionConfig>
  );
}
