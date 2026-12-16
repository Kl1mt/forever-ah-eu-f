-- 0009: professions, recipes and crafting calculations (spec 02 section 4, spec 08; P09).

CREATE TABLE profession (
    profession_id INT PRIMARY KEY,
    name          TEXT NOT NULL
);

-- status: 'ok' (product and reagents known), 'no_product' (no product resolved),
-- 'service' (an enchant or tinker: no tradable product by nature), 'no_reagents',
-- 'excluded' (by an override). Only 'ok' recipes are calculated.
-- source: 'blizzard', or 'override' when recipe_overrides.yaml changed the row.
CREATE TABLE recipe (
    recipe_id       INT PRIMARY KEY,
    profession_id   INT NOT NULL,
    tier            TEXT,
    category        TEXT,
    name            TEXT NOT NULL,
    crafted_item_id INT,
    yield_min       REAL NOT NULL DEFAULT 1,
    yield_max       REAL NOT NULL DEFAULT 1,
    cooldown_s      INT,
    source          TEXT NOT NULL CHECK (source IN ('blizzard', 'override')),
    status          TEXT NOT NULL
        CHECK (status IN ('ok', 'no_product', 'service', 'no_reagents', 'excluded')),
    product_by      TEXT,            -- how the product was found: 'api', 'faction', 'name', 'override'
    flags           TEXT[] NOT NULL DEFAULT '{}',  -- e.g. 'zero_qty_reagent' (listed with quantity 0)
    loaded_at       timestamptz NOT NULL DEFAULT now(),
    raw             JSONB
);
CREATE INDEX recipe_product ON recipe (crafted_item_id);

CREATE TABLE recipe_reagent (
    recipe_id INT NOT NULL REFERENCES recipe (recipe_id) ON DELETE CASCADE,
    item_id   INT NOT NULL,
    qty       INT NOT NULL CHECK (qty > 0),
    PRIMARY KEY (recipe_id, item_id)
);
CREATE INDEX recipe_reagent_item ON recipe_reagent (item_id);

-- One row per house and calculated recipe, replaced by every calculation run.
CREATE TABLE craft_calc (
    house_id       SMALLINT NOT NULL,
    recipe_id      INT NOT NULL,
    computed_at    timestamptz NOT NULL,
    cost_one       BIGINT,
    revenue_one    BIGINT,
    profit_one     BIGINT,
    best_qty       INT NOT NULL DEFAULT 0,
    profit_total   BIGINT,
    profit_per_day BIGINT,
    complete       BOOL NOT NULL,
    details        JSONB NOT NULL DEFAULT '{}',
    PRIMARY KEY (house_id, recipe_id)
);
CREATE INDEX opportunity_recipe ON opportunity (recipe_id) WHERE active AND recipe_id IS NOT NULL;
