-- Repeatable migration 001: stop the `api` role from reading all token hashes in `users`.
-- Grants a narrow SECURITY DEFINER lookup function with a fixed search_path instead.

CREATE OR REPLACE FUNCTION public.lookup_user_id(p_token_hash text)
RETURNS integer
LANGUAGE sql
SECURITY DEFINER
STABLE
SET search_path = pg_catalog, public
AS $$
  SELECT id FROM public.users WHERE token_hash = p_token_hash;
$$;

REVOKE ALL ON FUNCTION public.lookup_user_id(text) FROM PUBLIC;
GRANT EXECUTE ON FUNCTION public.lookup_user_id(text) TO api;
REVOKE SELECT ON TABLE public.users FROM api;
