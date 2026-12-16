# P09 vendor list review (task 3)

Reagents used by calculable recipes that either have no listing on house 111 or whose
lowest listing is more than three times the API's list price (`purchase_price /
purchase_quantity`). Live snapshot of house 111, 2026-12-16 about 15:00 UTC. None of them
is in `vendor_items.yaml` yet. The API's list price exists for almost every item, vendor
good or not, so most rows are **not** vendor goods; only you can say which are.

Mark the items that a vendor sells in unlimited supply; they go into `vendor_items.yaml`.
Items named `?` are unknown to Blizzard and Wowhead (not in the game yet).

## Listed, but above three times the list price

| Item id | Item | List price | Lowest on AH | Units listed | Recipes | Professions |
|---|---|---|---|---|---|---|
| 15407 | Cured Rugged Hide | 20s 0c | 9g 65s 89c | 988 | 143 | Engineering, Leatherworking, Tailoring |
| 249409 | Cerulean Dye | 3s 0c | 71s 40c | 856 | 127 | Enchanting, Engineering, Leatherworking, Tailoring |
| 12810 | Enchanted Leather | 20s 0c | 1g 33s 44c | 2399 | 120 | Blacksmithing, Enchanting, Engineering, Leatherworking, Tailoring |
| 12360 | Arcanite Bar | 2g 0s 0c | 23g 90s 50c | 527 | 89 | Blacksmithing, Engineering, Mining, Tailoring |
| 7080 | Essence of Water | 16s 0c | 4g 5s 99c | 1360 | 64 | Alchemy, Blacksmithing, Enchanting, Engineering, First Aid, Leatherworking, Tailoring |
| 14342 | Mooncloth | 1g 60s 0c | 41g 89s 99c | 212 | 61 | Leatherworking, Tailoring |
| 249430 | Magenta Dye | 10s 0c | 33s 99c | 863 | 61 | Enchanting, Engineering, Tailoring |
| 3478 | Coarse Grinding Stone | 40c | 2s 43c | 1728 | 54 | Blacksmithing |
| 12803 | Living Essence | 20s 0c | 5g 31s 99c | 594 | 50 | Alchemy, Blacksmithing, Engineering, Leatherworking, Tailoring |
| 7076 | Essence of Earth | 16s 0c | 1g 69s 50c | 343 | 47 | Alchemy, Blacksmithing, Enchanting, Engineering, Leatherworking, Tailoring |
| 12655 | Enchanted Thorium Bar | 20s 0c | 1g 35s 99c | 783 | 42 | Blacksmithing, Engineering |
| 3859 | Steel Bar | 2s 40c | 8s 97c | 6287 | 41 | Blacksmithing, Engineering |
| 7077 | Heart of Fire | 16s 0c | 79s 18c | 919 | 33 | Alchemy, Blacksmithing, Engineering, Leatherworking, Tailoring |
| 7067 | Elemental Earth | 16s 0c | 70s 0c | 1005 | 32 | Alchemy, Blacksmithing, Engineering, Leatherworking, Tailoring |
| 11371 | Dark Iron Bar | 24s 0c | 4g 37s 58c | 46 | 30 | Blacksmithing, Engineering |
| 12361 | Blue Sapphire | 2g 80s 0c | 9g 99s 98c | 42 | 28 | Blacksmithing, Engineering, Leatherworking |
| 20725 | Nexus Crystal | 1c | 41g 97s 99c | 167 | 27 | Blacksmithing, Enchanting, Engineering |
| 13463 | Dreamfoil | 4s 0c | 77s 0c | 4214 | 24 | Alchemy |
| 251290 | Legionite Bar | 2g 0s 0c | 27g 0s 0c | 77 | 21 | Blacksmithing, Engineering |
| 7069 | Elemental Air | 16s 0c | 1g 89s 0c | 794 | 21 | Alchemy, Blacksmithing, Engineering, Leatherworking, Tailoring |
| 16203 | Greater Eternal Essence | 1c | 3g 8s 99c | 1662 | 19 | Alchemy, Enchanting, Engineering, Tailoring |
| 14344 | Large Brilliant Shard | 1c | 1g 74s 88c | 2476 | 18 | Enchanting, Engineering, Tailoring |
| 11176 | Dream Dust | 1c | 19s 96c | 11540 | 17 | Alchemy, Enchanting, Leatherworking, Tailoring |
| 16204 | Illusion Dust | 1c | 14s 98c | 6257 | 17 | Enchanting, Engineering |
| 249429 | Pristine Scale | 15s 0c | 82s 88c | 2236 | 16 | Engineering, Leatherworking, Tailoring |
| 11178 | Large Radiant Shard | 1c | 99s 95c | 3642 | 14 | Enchanting, Tailoring |
| 8846 | Gromsblood | 10s 0c | 71s 0c | 5748 | 14 | Alchemy |
| 8838 | Sungrass | 2s 40c | 20s 99c | 8041 | 13 | Alchemy, Cooking, First Aid |
| 8153 | Wildvine | 20c | 84c | 2988 | 13 | Alchemy, Blacksmithing, Engineering, Leatherworking, Tailoring |
| 4359 | Handful of Copper Bolts | 50c | 1s 76c | 559 | 12 | Engineering |
| 16006 | Delicate Arcanite Converter | 4g 0s 0c | 26g 50s 94c | 86 | 12 | Engineering |
| 18631 | Truesilver Transformer | 1g 20s 0c | 4g 59s 99c | 205 | 12 | Engineering |
| 11137 | Vision Dust | 1c | 7s 49c | 11035 | 11 | Enchanting, Leatherworking, Tailoring |
| 14343 | Small Brilliant Shard | 1c | 64s 0c | 500 | 11 | Enchanting, Tailoring |
| 11139 | Large Glowing Shard | 1c | 33s 40c | 562 | 10 | Blacksmithing |
| 11382 | Blood of the Mountain | 30s 0c | 1g 65s 85c | 72 | 10 | Blacksmithing, Enchanting |
| 8839 | Blindweed | 15s 0c | 51s 93c | 5852 | 9 | Alchemy |
| 3819 | Wintersbite | 4s 0c | 23s 70c | 3612 | 8 | Alchemy |
| 13468 | Black Lotus | 40s 0c | 17g 43s 49c | 395 | 8 | Alchemy, Tailoring |
| 13464 | Golden Sansam | 4s 0c | 21s 32c | 4188 | 8 | Alchemy, First Aid |
| 11175 | Greater Nether Essence | 1c | 1g 76s 1c | 2124 | 8 | Enchanting, Engineering |
| 2452 | Swiftthistle | 60c | 4s 85c | 9822 | 8 | Alchemy, Cooking, Enchanting |
| 9061 | Goblin Rocket Fuel | 10s 0c | 90s 20c | 504 | 8 | Cooking, Engineering |
| 8836 | Arthas' Tears | 3s 80c | 37s 45c | 4744 | 8 | Alchemy, Herbalism |
| 248824 | Fel Hide | 30s 0c | 1g 99s 0c | 472 | 8 | Leatherworking |
| 248822 | Death Lotus | 60s 0c | 1g 90s 99c | 1506 | 7 | Alchemy, Blacksmithing, Engineering |
| 4363 | Copper Modulator | 2s 0c | 7s 0c | 510 | 7 | Engineering |
| 11083 | Soul Dust | 1c | 4s 75c | 2933 | 7 | Alchemy, Enchanting, Leatherworking |
| 8845 | Ghost Mushroom | 15s 0c | 63s 99c | 2091 | 7 | Alchemy |
| 3824 | Shadow Oil | 6s 0c | 29s 20c | 1060 | 6 | Alchemy, Blacksmithing, Leatherworking, Tailoring |
| 3829 | Frost Oil | 6s 0c | 39s 96c | 461 | 6 | Blacksmithing, Engineering, Tailoring |
| 11134 | Lesser Mystic Essence | 1c | 8s 80c | 837 | 6 | Enchanting, Tailoring |
| 13512 | Flask of Supreme Power | 2g 0s 0c | 37g 0s 80c | 311 | 6 | Alchemy, Blacksmithing |
| 3369 | Grave Moss | 1s 0c | 7s 0c | 2890 | 5 | Alchemy |
| 6889 | Small Egg | 16c | 2s 0c | 67287 | 5 | Cooking |
| 10978 | Small Glimmering Shard | 1c | 4s 74c | 3195 | 5 | Enchanting |
| 11082 | Greater Astral Essence | 1c | 19s 80c | 1395 | 5 | Enchanting |
| 15417 | Devilsaur Leather | 20s 0c | 99s 0c | 2665 | 5 | Blacksmithing, Leatherworking |
| 18262 | Elemental Sharpening Stone | 50s 0c | 2g 85s 0c | 727 | 5 | Blacksmithing |
| 6370 | Blackmouth Oil | 40c | 1s 95c | 5350 | 4 | Alchemy |
| 4402 | Small Flame Sac | 10s 0c | 37s 0c | 1195 | 4 | Alchemy, Cooking, Engineering |
| 10939 | Greater Magic Essence | 1c | 4s 99c | 5320 | 4 | Enchanting |
| 11084 | Large Glimmering Shard | 1c | 38s 97c | 2029 | 4 | Enchanting |
| 16202 | Lesser Eternal Essence | 1c | 1g 9s 72c | 2131 | 3 | Enchanting |
| 15410 | Scale of Onyxia | 2g 0s 0c | 7g 77s 98c | 119 | 3 | Alchemy, Leatherworking |
| 11177 | Small Radiant Shard | 1c | 74s 98c | 695 | 3 | Enchanting |
| 11174 | Lesser Nether Essence | 1c | 57s 99c | 731 | 3 | Enchanting |
| 11135 | Greater Mystic Essence | 1c | 25s 80c | 1628 | 3 | Enchanting |
| 2459 | Swiftness Potion | 1s 0c | 8s 39c | 1053 | 3 | Blacksmithing, Enchanting, Leatherworking |
| 12223 | Meaty Bat Wing | 16c | 2s 65c | 1769 | 2 | Cooking |
| 12363 | Arcane Crystal | 80s 0c | 11g 5s 0c | 697 | 2 | Alchemy, Engineering |
| 13510 | Flask of the Titans | 2g 0s 0c | 35g 89s 99c | 115 | 2 | Alchemy, Blacksmithing |
| 13511 | Flask of Distilled Wisdom | 2g 0s 0c | 37g 99s 98c | 165 | 2 | Alchemy, Blacksmithing |
| 3391 | Elixir of Ogre Strength | 80c | 5s 75c | 452 | 2 | Blacksmithing, Leatherworking |
| 2672 | Stringy Wolf Meat | 16c | 74c | 1510 | 2 | Cooking |
| 248821 | Demonsage | 9s 0c | 2g 18s 87c | 2648 | 2 | Alchemy |
| 248823 | Marefoil | 6s 0c | 1g 86s 95c | 1772 | 2 | Alchemy |
| 260796 | No Slip SAF-T Padding | 8s 0c | 43s 88c | 231 | 2 | Engineering |
| 6522 | Deviate Fish | 16c | 6s 94c | 2407 | 2 | Alchemy, Cooking |
| 260799 | SAF-T Bell | 10s 0c | 70s 0c | 51 | 1 | Engineering |
| 13513 | Flask of Chromatic Resistance | 2g 0s 0c | 22g 67s 67c | 72 | 1 | Alchemy |
| 13755 | Raw Winter Squid | 28c | 1s 7c | 12040 | 1 | Cooking |
| 13893 | Large Raw Mightfish | 60c | 12s 9c | 2484 | 1 | Cooking |
| 249399 | Frilled Lichen | 1s 20c | 29s 50c | 1689 | 1 | Alchemy |
| 15409 | Refined Deeprock Salt | 40s 0c | 17g 65s 39c | 739 | 1 | Leatherworking |
| 3390 | Elixir of Lesser Agility | 1s 40c | 9s 65c | 331 | 1 | Leatherworking |
| 16005 | Dark Iron Bomb | 50s 0c | 1g 80s 30c | 65 | 1 | Engineering |
| 9206 | Elixir of Greater Strength | 28s 0c | 1g 1s 95c | 2045 | 1 | Leatherworking |
| 16206 | Arcanite Rod | 40s 0c | 78g 44s 99c | 58 | 1 | Enchanting |
| 17056 | Light Feather | 30c | 2s 99c | 28841 | 1 | Engineering |
| 18168 | Force Reactive Disk | 28g 20s 82c | 399g 0s 0c | 1 | 1 | Engineering |
| 18255 | Runn Tum Tuber | 60c | 5s 48c | 1276 | 1 | Cooking |
| 2894 | Rhapsody Malt | 50c | 1s 74c | 658 | 1 | Cooking |
| 18984 | Dimensional Ripper - Everlook | 2g 0s 0c | 12g 8s 95c | 43 | 1 | Engineering |
| 18986 | Ultrasafe Transporter: Gadgetzan | 2g 0s 0c | 14g 70s 53c | 3 | 1 | Engineering |
| 20424 | Sandworm Meat | 7s 0c | 40s 91c | 1149 | 1 | Cooking |
| 2775 | Silver Ore | 3s 0c | 9s 45c | 2255 | 1 | Mining |
| 2770 | Copper Ore | 20c | 1s 23c | 23717 | 1 | Mining |
| 251524 | Whimsyfin | 16c | 6s 40c | 695 | 1 | Cooking |
| 2673 | Coyote Meat | 40c | 5s 14c | 1198 | 1 | Cooking |
| 6338 | Silver Rod | 5s 0c | 22s 49c | 235 | 1 | Enchanting |
| 2457 | Elixir of Minor Agility | 60c | 7s 49c | 2418 | 1 | Leatherworking |
| 260784 | SAF-T Tabs | 20c | 75s 0c | 7 | 1 | Engineering |
| 5373 | Lucky Charm | 2s 90c | 26s 60c | 84 | 1 | Leatherworking |
| 5466 | Scorpid Stinger | 32c | 3s 46c | 1360 | 1 | Cooking |
| 5082 | Thin Kodo Leather | 1s 0c | 4s 45c | 260 | 1 | Leatherworking |
| 4611 | Blue Pearl | 2s 0c | 22s 20c | 451 | 1 | Engineering |
| 11040 | Morrowgrain | 4c | 18s 25c | 2384 | 1 | Tailoring |
| 260823 | Dimensional Transporter - Mt. Hyjal | 2g 0s 0c | 60g 99s 95c | 17 | 1 | Engineering |
| 5467 | Kodo Meat | 30c | 2s 19c | 2543 | 1 | Cooking |
| 6358 | Oily Blackmouth | 16c | 74c | 5695 | 1 | Alchemy |
| 5468 | Soft Frenzy Flesh | 48c | 4s 0c | 251 | 1 | Cooking |
| 248819 | Fel Crystal | 1g 20s 0c | 14g 99s 0c | 140 | 1 | Alchemy |
| 12784 | Arcanite Reaper | 36g 51s 81c | 910g 0s 0c | 1 | 1 | Blacksmithing |
| 12790 | Arcanite Champion | 37g 30s 98c | 555g 99s 90c | 1 | 1 | Blacksmithing |
| 10576 | Mithril Mechanical Dragonling | 2g 40s 0c | 16g 98s 0c | 10 | 1 | Engineering |
| 5469 | Strider Meat | 36c | 1s 13c | 6177 | 1 | Cooking |
| 13422 | Stonescale Eel | 40c | 1s 59c | 22324 | 1 | Alchemy |
| 13444 | Major Mana Potion | 60s 0c | 1g 83s 49c | 835 | 1 | Leatherworking |

## Not listed on house 111

| Item id | Item | List price | Recipes | Professions |
|---|---|---|---|---|
| 19726 | Bloodvine | 20s 0c | 33 | Blacksmithing, Engineering, Leatherworking, Tailoring |
| 17010 | Fiery Core | 80s 0c | 29 | Blacksmithing, Engineering, Leatherworking, Mining, Tailoring |
| 17011 | Lava Core | 80s 0c | 27 | Blacksmithing, Engineering, Leatherworking, Tailoring |
| 234003 | ? | - | 26 | Blacksmithing, Enchanting, Engineering |
| 221021 | ? | - | 19 | Alchemy, Blacksmithing, Engineering, Leatherworking, Tailoring |
| 220688 | ? | - | 18 | Alchemy, Blacksmithing, Engineering, Leatherworking, Tailoring |
| 234012 | Hive Thistle | 60c | 17 | Alchemy, Enchanting, Engineering |
| 236656 | ? | - | 16 | Blacksmithing, Leatherworking, Tailoring |
| 234007 | ? | - | 14 | Enchanting, Engineering, Leatherworking, Tailoring |
| 12938 | Blood of Heroes | 0c | 14 | Alchemy, Blacksmithing, Leatherworking, Tailoring |
| 234011 | ? | - | 14 | Alchemy, Enchanting, Engineering |
| 22202 | Small Obsidian Shard | 1g 0s 0c | 14 | Blacksmithing, Engineering |
| 22682 | Frozen Rune | 8g 0s 0c | 13 | Blacksmithing, Leatherworking, Tailoring |
| 234009 | ? | - | 11 | Engineering, Leatherworking, Tailoring |
| 234010 | ? | - | 10 | Alchemy, Enchanting, Engineering |
| 17012 | Core Leather | 40s 0c | 9 | Blacksmithing, Leatherworking, Tailoring |
| 12662 | Demonic Rune | 24s 0c | 9 | Blacksmithing, Tailoring |
| 234004 | ? | - | 9 | Blacksmithing, Enchanting |
| 19774 | Souldarite | 2g 0s 0c | 8 | Blacksmithing, Engineering |
| 22203 | Large Obsidian Shard | 2g 0s 0c | 8 | Blacksmithing |
| 213369 | Faintly Glowing Leather | 35s 0c | 8 | Blacksmithing, Engineering, Leatherworking, Tailoring |
| 234008 | ? | - | 6 | Enchanting, Engineering, Tailoring |
| 234006 | ? | - | 6 | Alchemy, Blacksmithing, Enchanting |
| 213379 | Hyperconductive Arcano-Filament | 35s 0c | 6 | Blacksmithing, Engineering, Leatherworking, Tailoring |
| 20381 | Dreamscale | 2g 0s 0c | 6 | Blacksmithing, Leatherworking, Tailoring |
| 213376 | Low-Background Truesilver Plates | 0c | 5 | Blacksmithing, Engineering, Leatherworking |
| 234005 | ? | - | 5 | Enchanting, Engineering |
| 213372 | ? | - | 4 | Leatherworking, Tailoring |
| 211422 | ? | - | 4 | Blacksmithing, Leatherworking, Tailoring |
| 20871 | Obsidian Idol | 0c | 4 | Blacksmithing |
| 18240 | Ogre Tannin | 0c | 4 | Leatherworking, Tailoring |
| 20872 | Vermillion Idol | 0c | 3 | Blacksmithing |
| 19767 | Primal Bat Leather | 80s 0c | 3 | Leatherworking |
| 12753 | Skin of Shadow | 0c | 3 | Blacksmithing, Leatherworking |
| 239016 | Holy Salts | 0c | 3 | Cooking |
| 238737 | Tinkerbox | - | 3 | Engineering |
| 220689 | ? | - | 3 | Engineering |
| 215430 | Gnomeregan Fallout | 10s 0c | 3 | Alchemy, Engineering |
| 213383 | Polished Truesilver Gears | 0c | 3 | Blacksmithing, Engineering |
| 20873 | Alabaster Idol | 0c | 3 | Blacksmithing |
| 213371 | Crate of Tainted Gniodine Solution | 0c | 2 | Alchemy |
| 17203 | Sulfuron Ingot | 40g 0s 0c | 2 | Blacksmithing |
| 18251 | Core Armor Kit | 2g 0s 0c | 2 | Leatherworking |
| 19768 | Primal Tiger Leather | 80s 0c | 2 | Leatherworking |
| 20882 | Idol of War | 0c | 2 | Blacksmithing |
| 239017 | Exquisite Spices | 0c | 2 | Cooking |
| 13756 | Raw Summer Bass | 1s 80c | 1 | Cooking |
| 10543 | Goblin Construction Helmet | 1g 75s 86c | 1 | Engineering |
| 18562 | Elementium Ore | 40g 0s 0c | 1 | Mining |
| 19943 | Massive Mojo | 80s 0c | 1 | Alchemy |
| 20867 | Onyx Idol | 0c | 1 | Blacksmithing |
| 20868 | Lambent Idol | 0c | 1 | Engineering |
| 20870 | Jasper Idol | 0c | 1 | Engineering |
| 20874 | Idol of the Sun | 0c | 1 | Blacksmithing |
| 20875 | Idol of Night | 0c | 1 | Blacksmithing |
| 20876 | Idol of Death | 0c | 1 | Blacksmithing |
| 20877 | Idol of the Sage | 0c | 1 | Blacksmithing |
| 20878 | Idol of Rebirth | 0c | 1 | Blacksmithing |
| 20879 | Idol of Life | 0c | 1 | Blacksmithing |
| 20881 | Idol of Strife | 0c | 1 | Engineering |
| 21024 | Chimaerok Tenderloin | 0c | 1 | Cooking |
| 23567 | DEPRECATED ITEM | 0c | 1 | First Aid |
| 213370 | Irradiated Leather Scraps | 0c | 1 | Leatherworking |
| 213373 | Reflective Scrapmetal | 0c | 1 | Blacksmithing |
| 213378 | Unstable Microfilament | 0c | 1 | Tailoring |
| 213381 | Pile of Tarnished Gears | 0c | 1 | Engineering |
| 252948 | Cleansed Felbloom | - | 1 | Cooking |
| 221312 | ? | - | 1 | Alchemy |
| 227813 | Drinkable Stratholme Holy Water | - | 1 | Cooking |
| 5051 | Dig Rat | 1c | 1 | Cooking |
| 238786 | Schematic: Tinker: Teleport | - | 1 | Engineering |
| 238787 | Schematic: Tinker: Nitro Boosts | - | 1 | Engineering |
| 238788 | Schematic: Tinker: Magnetic Displacement | - | 1 | Engineering |
| 12796 | Hammer of the Titans | 35g 45s 64c | 1 | Blacksmithing |
| 12797 | Frostguard | 28g 47s 16c | 1 | Blacksmithing |
