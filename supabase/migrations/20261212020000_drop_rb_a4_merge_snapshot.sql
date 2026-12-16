-- Drop the leftover rollback snapshot from the 6 Dec A4 duplicate-product merge.
-- It was created by hand-run SQL, has RLS off and default grants, so anon/authenticated
-- could read and write it. The merge is long settled and nothing in the codebase reads it.
-- It held 5 rows of ids only (listing/product/image/recently-viewed references).
--
-- Not reversible (data not recreated). Down: none needed; the table was never part of the schema.

drop table if exists public._rb_a4_merge;
