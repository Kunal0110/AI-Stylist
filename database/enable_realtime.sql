-- Enable Realtime for user_wardrobe table
-- Run this in the Supabase SQL Editor

begin;
  -- Ensure publication exists (it usually does)
  -- cast to check if we can add it
  alter publication supabase_realtime add table user_wardrobe;
commit;
