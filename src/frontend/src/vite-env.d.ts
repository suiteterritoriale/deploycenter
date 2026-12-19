/// <reference types="vite/client" />

interface ImportMetaEnv {
  readonly NEXT_PUBLIC_API_ORIGIN?: string;
  readonly NEXT_PUBLIC_FEEDBACK_WIDGET_API_URL?: string;
  readonly NEXT_PUBLIC_FEEDBACK_WIDGET_PATH?: string;
  readonly NEXT_PUBLIC_FEEDBACK_WIDGET_CHANNEL?: string;
}

interface ImportMeta {
  readonly env: ImportMetaEnv;
}
