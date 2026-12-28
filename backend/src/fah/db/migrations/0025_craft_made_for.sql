-- 0025: which craft a sub-craft was logged for (spec 09 section 3).
--
-- "I crafted this" also logs the crafts that made its missing reagents (Smelt Thorium for
-- Transmute: Arcanite). Each has a `batch` of its own, because a product costs what its own
-- batch used. `made_for` is the batch of the craft that was logged: deleting that one
-- deletes them too. NULL: the user logged this trade by itself.

ALTER TABLE trade ADD COLUMN made_for BIGINT;
