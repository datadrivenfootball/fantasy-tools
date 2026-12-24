// JEG-616 step 4: agent-callable values endpoint (Supabase edge function). The handler is handler.ts, the
// shared core this function and get-values-public serve (JEG-1906); this entry serves the private profile.
//
// Deploy: supabase functions deploy get-values --no-verify-jwt

import { createHandler } from "./handler.ts";

Deno.serve(createHandler("private"));
