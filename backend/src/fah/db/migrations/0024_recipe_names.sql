-- 0024: recipe items are matched whatever the punctuation (spec 08 section 2b).
--
-- Blizzard names the recipe "Transmute: Arcanite" and the item that teaches it "Recipe:
-- Transmute Arcanite". Compared exactly, 18 of the 1,972 recipe items found no recipe, among
-- them those of all 13 transmutes, so their skill was unknown and everybody counted as able.
-- `recipes.plain_name` and `recipes.taught_name` are the same rule in Python.

-- The letters and digits of a name in lower case; NULL when it has none.
CREATE FUNCTION plain_name(name TEXT) RETURNS TEXT
LANGUAGE sql IMMUTABLE PARALLEL SAFE AS $$
    SELECT nullif(lower(regexp_replace(name, '[^A-Za-z0-9]+', '', 'g')), '')
$$;

-- What a recipe item named `<Prefix>: <recipe name>` teaches, as `plain_name` writes it.
CREATE FUNCTION taught_name(item_name TEXT) RETURNS TEXT
LANGUAGE sql IMMUTABLE PARALLEL SAFE AS $$
    SELECT CASE WHEN strpos(item_name, ': ') > 0
        THEN plain_name(substr(item_name, strpos(item_name, ': ') + 2)) END
$$;

-- A recipe item is a class-9 item that requires the recipe's profession. Several items can
-- teach one recipe; the lowest skill counts.
CREATE OR REPLACE VIEW recipe_skill AS
SELECT r.recipe_id, min(i.skill_level)::int AS required_skill
FROM recipe r
JOIN item i
  ON i.skill_profession_id = r.profession_id
 AND i.class_id = 9
 AND taught_name(i.name) = plain_name(r.name)
GROUP BY r.recipe_id;
