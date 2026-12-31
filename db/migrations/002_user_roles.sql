-- Repeatable migration 002: add role column (default 'user') and SECURITY DEFINER lookup returning (id, role).

ALTER TABLE public.users
  ADD COLUMN IF NOT EXISTS role text NOT NULL DEFAULT 'user';

DO $$
BEGIN
  IF NOT EXISTS (
    SELECT 1 FROM pg_constraint
    WHERE conname = 'users_role_check' AND conrelid = 'public.users'::regclass
  ) THEN
    ALTER TABLE public.users
      ADD CONSTRAINT users_role_check CHECK (role IN ('user', 'admin'));
  END IF;
END $$;

CREATE OR REPLACE FUNCTION public.lookup_user(p_token_hash text)
RETURNS TABLE(id integer, role text)
LANGUAGE sql
SECURITY DEFINER
STABLE
SET search_path = pg_catalog, public
AS $$
  SELECT u.id, u.role FROM public.users u WHERE u.token_hash = p_token_hash;
$$;

REVOKE ALL ON FUNCTION public.lookup_user(text) FROM PUBLIC;
GRANT EXECUTE ON FUNCTION public.lookup_user(text) TO api;
