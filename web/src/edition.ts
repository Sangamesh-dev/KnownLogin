// What only the browser demo on GitHub Pages shows. The normal build has none of it: there, vite.config.ts does not put
// demo/edition.tsx in the place of this file.
import type { ComponentType, ReactNode } from "react";

export interface BrowserDemo {
  Label: ComponentType<{ reset: () => Promise<void> }>;
  intro: ReactNode; // the top of "Try a login"
  aboutFullApp: ReactNode; // the top of "How it works"
  noSuchLogin: string;
}

export const browserDemo: BrowserDemo | undefined = undefined;
