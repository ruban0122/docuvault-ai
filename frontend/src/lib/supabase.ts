import { createClient } from "@supabase/supabase-js";

// The anon key is meant to be public: it only allows what Supabase Auth and
// row level security allow. Never put the service_role key in the frontend.
export const supabase = createClient(
  process.env.NEXT_PUBLIC_SUPABASE_URL!,
  process.env.NEXT_PUBLIC_SUPABASE_ANON_KEY!,
);
