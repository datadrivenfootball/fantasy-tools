// JEG-1906: the public values endpoint (docs/public-build-spec.md section 6, docs/public-endpoint.md). Same
// bundle, pipeline and league mapping as get-values (get-values/handler.ts); every answer goes through the
// public field allowlist (get-values/public-profile.ts), so no reply names an input.
//
// Env: DDF_SITE_ORIGIN (where the bundle is read, as get-values), DDF_PUBLIC_SITE_URL (the public site's address
// for the attribution; unset until launch).
//
// Deploy (only after Jeremy's explicit yes): supabase functions deploy get-values-public --no-verify-jwt

import { createHandler } from "../get-values/handler.ts";

Deno.serve(createHandler("public"));
