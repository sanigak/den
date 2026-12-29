# Den TV scenery

Doc ID `den_tv_scenery`

## Selection

These 109 photographs represent 109 US National Park Service destinations.
The set includes national parks, national monuments, seashores, preserves,
and other park units. Each destination contributes a single image.
The captions pair short observations or questions with details from the
linked park's overview, photo record or description. The NPS image metadata
and descriptions come from the [NPS parks API](https://www.nps.gov/subjects/developer/faqs.htm).

## Rights and delivery

The [NPS image policy](https://www.nps.gov/media/photo/gallery-item.htm?gid=139D5FE0-2D51-4F1D-89F9-8EFA2CDD6F55&id=29d837e7-ec15-4408-a103-44fedbd87257)
identifies images credited to NPS without a copyright symbol as public domain.
This collection uses only photos meeting that condition and retains the
named photographers and permit information where provided. Each credit below
links directly to the original. The on-screen credit opens the park page
with its gallery and additional context.

The web app serves local JPEGs from `myapp/static/den/tv/scenery/`.
These are the park service's own size variants requested with
`?width=1680&height=1050&mode=crop&quality=80`. The player may crop
the photo further to fit the screen. Browsers load these photos directly
from Den without contacting an outside image provider during playback.

## Maintenance

See [the card contract](schema/den_tv_scenery.csv). Keep the JSON card,
local photo, credits table and deployment allowlist together. When adding
a card, verify its NPS image record, attribution and caption against the
source. Check the local JPEG decodes, has a unique file hash and a width
of at least 1050 pixels. Confirm the on-screen credit opens the matching
park page and inspect both wide and phone views.

## Catalog

| Local file | Park page | Original photo and credit |
| --- | --- | --- |
| `acad.jpg` | [Acadia · Maine](https://www.nps.gov/acad/index.htm) | [NPS / Kelsey Graczyk](https://www.nps.gov/common/uploads/structured_data/5BBC4ED2-F4B2-FF45-A0FB1ECECE8EC285.jpg) |
| `apis.jpg` | [Apostle Islands · Wisconsin](https://www.nps.gov/apis/index.htm) | [NPS / Billy Flynn](https://www.nps.gov/common/uploads/structured_data/2E9C107A-B16A-51C0-56D38A61F9AE0F4F.jpg) |
| `arch.jpg` | [Arches · Utah](https://www.nps.gov/arch/index.htm) | [NPS / Neal Herbert](https://www.nps.gov/common/uploads/structured_data/CDBBADB9-96FA-A432-50C0801C838743F9.jpg) |
| `asis.jpg` | [Assateague Island · MD & VA](https://www.nps.gov/asis/index.htm) | [NPS](https://www.nps.gov/common/uploads/structured_data/3C809F06-1DD8-B71B-0B39C9B927D2C688.jpg) |
| `badl.jpg` | [Badlands · South Dakota](https://www.nps.gov/badl/index.htm) | [NPS](https://www.nps.gov/common/uploads/structured_data/3C82EE63-1DD8-B71B-0BD6EE0FDCB5D402.jpg) |
| `band.jpg` | [Bandelier · New Mexico](https://www.nps.gov/band/index.htm) | [NPS / Sally King](https://www.nps.gov/common/uploads/structured_data/3C830E07-1DD8-B71B-0B19DE78174BBC7F.jpg) |
| `bela.jpg` | [Bering Land Bridge · Alaska](https://www.nps.gov/bela/index.htm) | [NPS / Roy Wood](https://www.nps.gov/common/uploads/structured_data/3C7A859F-1DD8-B71B-0B24F438FBCB2BE9.jpg) |
| `bibe.jpg` | [Big Bend · Texas](https://www.nps.gov/bibe/index.htm) | [NPS / B. Trester](https://www.nps.gov/common/uploads/structured_data/8AEFBCCC-0C9E-92DD-5E2B311EC6DA0339.jpg) |
| `bicy.jpg` | [Big Cypress · Florida](https://www.nps.gov/bicy/index.htm) | [NPS](https://www.nps.gov/common/uploads/structured_data/C251B53C-FE76-6924-BEC14D7FA6DC2A57.jpg) |
| `bisc.jpg` | [Biscayne · Florida](https://www.nps.gov/bisc/index.htm) | [NPS](https://www.nps.gov/common/uploads/structured_data/3C870A07-1DD8-B71B-0B9BA7F6549AD537.jpg) |
| `blca.jpg` | [Black Canyon of the Gunnison · Colorado](https://www.nps.gov/blca/index.htm) | [NPS / Lynch](https://www.nps.gov/common/uploads/structured_data/3C8166E8-1DD8-B71B-0BDEB9A4EEEED807.jpg) |
| `blri.jpg` | [Blue Ridge Parkway · NC & VA](https://www.nps.gov/blri/index.htm) | [NPS](https://www.nps.gov/common/uploads/structured_data/3C80E68A-1DD8-B71B-0B6752AF1737BF62.jpg) |
| `brca.jpg` | [Bryce Canyon · Utah](https://www.nps.gov/brca/index.htm) | [NPS / Keith Moore](https://www.nps.gov/common/uploads/structured_data/600067EF-E1B2-18B1-6120394EC23521DB.jpg) |
| `buff.jpg` | [Buffalo National River · Arkansas](https://www.nps.gov/buff/index.htm) | [NPS](https://www.nps.gov/common/uploads/structured_data/3C7AAA8F-1DD8-B71B-0B030B40F222703A.jpg) |
| `cabr.jpg` | [Cabrillo · California](https://www.nps.gov/cabr/index.htm) | [NPS / Mike Nelson](https://www.nps.gov/common/uploads/structured_data/3C83BF81-1DD8-B71B-0B1070022CDC04D6.jpg) |
| `caco.jpg` | [Cape Cod · Massachusetts](https://www.nps.gov/caco/index.htm) | [NPS](https://www.nps.gov/common/uploads/structured_data/3C853027-1DD8-B71B-0B7E332E35FF7626.jpg) |
| `caha.jpg` | [Cape Hatteras · North Carolina](https://www.nps.gov/caha/index.htm) | [NPS](https://www.nps.gov/common/uploads/structured_data/A448D4F3-C919-60FE-EBA4F812CD985CD5.jpg) |
| `calo.jpg` | [Cape Lookout · North Carolina](https://www.nps.gov/calo/index.htm) | [NPS](https://www.nps.gov/common/uploads/structured_data/3C86A358-1DD8-B71B-0BC275CB93DB8D43.jpg) |
| `cany.jpg` | [Canyonlands · Utah](https://www.nps.gov/cany/index.htm) | [NPS / Neal Herbert](https://www.nps.gov/common/uploads/structured_data/3C7A5677-1DD8-B71B-0BD6CF7287668A78.jpg) |
| `care.jpg` | [Capitol Reef · Utah](https://www.nps.gov/care/index.htm) | [NPS](https://www.nps.gov/common/uploads/structured_data/3C82E601-1DD8-B71B-0BCB6A40DE28B1CB.jpg) |
| `cave.jpg` | [Carlsbad Caverns · New Mexico](https://www.nps.gov/cave/index.htm) | [NPS / Michael Larson](https://www.nps.gov/common/uploads/structured_data/29C3C977-AAE6-B7FD-3C107828D704A5CB.jpg) |
| `cavo.jpg` | [Capulin Volcano · New Mexico](https://www.nps.gov/cavo/index.htm) | [NPS](https://www.nps.gov/common/uploads/structured_data/3C84FDF7-1DD8-B71B-0B21AAE5CD8316CB.jpg) |
| `cebr.jpg` | [Cedar Breaks · Utah](https://www.nps.gov/cebr/index.htm) | [NPS](https://www.nps.gov/common/uploads/structured_data/3C7E0210-1DD8-B71B-0B157C7B966EF93B.jpg) |
| `chir.jpg` | [Chiricahua · Arizona](https://www.nps.gov/chir/index.htm) | [NPS](https://www.nps.gov/common/uploads/structured_data/3B5D3231-05C6-7AC9-6B5F41333C40B966.jpg) |
| `colm.jpg` | [Colorado National Monument](https://www.nps.gov/colm/index.htm) | [NPS](https://www.nps.gov/common/uploads/structured_data/9DAD9E70-FE9C-A507-CCD4F5B8E14B26E4.jpg) |
| `cong.jpg` | [Congaree · South Carolina](https://www.nps.gov/cong/index.htm) | [NPS](https://www.nps.gov/common/uploads/structured_data/1E4A1941-EF4F-C617-E6E802845527D9B9.jpg) |
| `crla.jpg` | [Crater Lake · Oregon](https://www.nps.gov/crla/index.htm) | [NPS](https://www.nps.gov/common/uploads/structured_data/3C7B227E-1DD8-B71B-0BEECDD24771C381.jpg) |
| `crmo.jpg` | [Craters of the Moon · Idaho](https://www.nps.gov/crmo/index.htm) | [NPS / David Hunter](https://www.nps.gov/common/uploads/structured_data/B16BC206-D6C6-B749-116D4D4945C41B43.jpg) |
| `cuis.jpg` | [Cumberland Island · Georgia](https://www.nps.gov/cuis/index.htm) | [NPS](https://www.nps.gov/common/uploads/structured_data/3C805E82-1DD8-B71B-0B894349D0BBFF6B.jpg) |
| `cuva.jpg` | [Cuyahoga Valley · Ohio](https://www.nps.gov/cuva/index.htm) | [NPS / D.J. Reiser](https://www.nps.gov/common/uploads/structured_data/F82FA0CD-D84B-D131-1A778346760D24FB.jpg) |
| `dena.jpg` | [Denali · Alaska](https://www.nps.gov/dena/index.htm) | [NPS / Nathan Kostegian](https://www.nps.gov/common/uploads/structured_data/3C83C9C7-1DD8-B71B-0B9B669ED961F97E.jpg) |
| `depo.jpg` | [Devils Postpile · California](https://www.nps.gov/depo/index.htm) | [NPS](https://www.nps.gov/common/uploads/structured_data/3C7D873E-1DD8-B71B-0BF8E731254A9D7E.jpg) |
| `deto.jpg` | [Devils Tower · Wyoming](https://www.nps.gov/deto/index.htm) | [NPS / S. Carter](https://www.nps.gov/common/uploads/structured_data/3C812C79-1DD8-B71B-0BC6A4C111355453.jpg) |
| `deva.jpg` | [Death Valley · CA & NV](https://www.nps.gov/deva/index.htm) | [NPS](https://www.nps.gov/common/uploads/structured_data/84A6F4EF-9F8D-2784-0B3D03B4C5103EF8.jpg) |
| `dewa.jpg` | [Delaware Water Gap · NJ & PA](https://www.nps.gov/dewa/index.htm) | [NPS](https://www.nps.gov/common/uploads/structured_data/3C79C832-1DD8-B71B-0BAACF8A16A81B90.jpg) |
| `dino.jpg` | [Dinosaur · CO & UT](https://www.nps.gov/dino/index.htm) | [NPS / Jacob W. Frank](https://www.nps.gov/common/uploads/structured_data/3C83DB2E-1DD8-B71B-0BC525C50D4409F6.jpg) |
| `drto.jpg` | [Dry Tortugas · Florida](https://www.nps.gov/drto/index.htm) | [NPS / Brandon Cintron Gerena](https://www.nps.gov/common/uploads/structured_data/118820B9-C5E9-8F61-A13518524D564AE8.jpg) |
| `fiis.jpg` | [Fire Island · New York](https://www.nps.gov/fiis/index.htm) | [NPS](https://www.nps.gov/common/uploads/structured_data/369256A0-D897-7A7A-0015659B62EF66C4.jpg) |
| `gaar.jpg` | [Gates of the Arctic · Alaska](https://www.nps.gov/gaar/index.htm) | [NPS / Sean Tevebaugh](https://www.nps.gov/common/uploads/structured_data/3C7A8B6B-1DD8-B71B-0B8B89FE0C6B6F4F.jpg) |
| `glac.jpg` | [Glacier · Montana](https://www.nps.gov/glac/index.htm) | [NPS](https://www.nps.gov/common/uploads/structured_data/52AA1BF2-F8F7-F07B-0B0DA9EBED705589.jpg) |
| `glba.jpg` | [Glacier Bay · Alaska](https://www.nps.gov/glba/index.htm) | [NPS](https://www.nps.gov/common/uploads/structured_data/3C790BBF-1DD8-B71B-0B0AE92D0B9C24EB.jpg) |
| `glca.jpg` | [Glen Canyon · AZ & UT](https://www.nps.gov/glca/index.htm) | [NPS](https://www.nps.gov/common/uploads/structured_data/3C7F1785-1DD8-B71B-0B81A2F06EBCF732.jpg) |
| `goga.jpg` | [Golden Gate · California](https://www.nps.gov/goga/index.htm) | [NPS / Will Elder](https://www.nps.gov/common/uploads/structured_data/3C7FEE17-1DD8-B71B-0BA285725552D8E3.jpg) |
| `grba.jpg` | [Great Basin · Nevada](https://www.nps.gov/grba/index.htm) | [NPS](https://www.nps.gov/common/uploads/structured_data/7B7499DC-0524-6350-FEE17484562DE778.jpg) |
| `grca.jpg` | [Grand Canyon · Arizona](https://www.nps.gov/grca/index.htm) | [NPS / M. Quinn](https://www.nps.gov/common/uploads/structured_data/6D4E8EE9-CBB3-C067-D68889233F7AAF8F.jpg) |
| `grfa.jpg` | [Great Falls · Virginia](https://www.nps.gov/grfa/index.htm) | [NPS](https://www.nps.gov/common/uploads/structured_data/F3DA0A97-C846-5EA6-71FA0794AC7D6D2A.jpg) |
| `grpo.jpg` | [Grand Portage · Minnesota](https://www.nps.gov/grpo/index.htm) | [NPS](https://www.nps.gov/common/uploads/structured_data/7BB4A2E5-EF50-21A2-E590D580DE06718A.jpg) |
| `grsa.jpg` | [Great Sand Dunes · Colorado](https://www.nps.gov/grsa/index.htm) | [NPS / Patrick Myers](https://www.nps.gov/common/uploads/structured_data/BC4ACB4C-0A6D-0188-E9A6AA1217827461.jpg) |
| `grsm.jpg` | [Great Smoky Mountains · NC & TN](https://www.nps.gov/grsm/index.htm) | [NPS](https://www.nps.gov/common/uploads/structured_data/3C80F1CC-1DD8-B71B-0B784AC1BCA74166.jpg) |
| `grte.jpg` | [Grand Teton · Wyoming](https://www.nps.gov/grte/index.htm) | [NPS / Adams](https://www.nps.gov/common/uploads/structured_data/30DE9836-DB10-F135-17C721D9E0FCAF9D.jpg) |
| `gumo.jpg` | [Guadalupe Mountains · Texas](https://www.nps.gov/gumo/index.htm) | [NPS / Bieri](https://www.nps.gov/common/uploads/structured_data/3C825533-1DD8-B71B-0B6FDF436F604A3C.jpg) |
| `hale.jpg` | [Haleakalā · Hawaiʻi](https://www.nps.gov/hale/index.htm) | [NPS](https://www.nps.gov/common/uploads/structured_data/3C87A368-1DD8-B71B-0BD44B189D0D9368.jpg) |
| `havo.jpg` | [Hawaiʻi Volcanoes · Hawaiʻi](https://www.nps.gov/havo/index.htm) | [NPS](https://www.nps.gov/common/uploads/structured_data/DB1AA9A9-DDAE-CF83-7EDB42B91684D801.jpg) |
| `hosp.jpg` | [Hot Springs · Arkansas](https://www.nps.gov/hosp/index.htm) | [NPS](https://www.nps.gov/common/uploads/structured_data/2417D601-FF9E-BFD8-5C6BD4375064FAD1.jpg) |
| `indu.jpg` | [Indiana Dunes · Indiana](https://www.nps.gov/indu/index.htm) | [NPS](https://www.nps.gov/common/uploads/structured_data/9253EDFB-AAFD-E111-B985CD2747F5C48F.jpg) |
| `isro.jpg` | [Isle Royale · Michigan](https://www.nps.gov/isro/index.htm) | [NPS / Paul Brown](https://www.nps.gov/common/uploads/structured_data/3C7AC8F5-1DD8-B71B-0B661B7FF90F5407.jpg) |
| `jeff.jpg` | [Gateway Arch · Missouri](https://www.nps.gov/jeff/index.htm) | [NPS / Jennifer Clark](https://www.nps.gov/common/uploads/structured_data/0994EFCF-D603-8430-46D02EF520597633.jpeg) |
| `joda.jpg` | [John Day Fossil Beds · Oregon](https://www.nps.gov/joda/index.htm) | [NPS / Scott Ritner](https://www.nps.gov/common/uploads/structured_data/3C848785-1DD8-B71B-0B846784B96C76EE.jpg) |
| `jotr.jpg` | [Joshua Tree · California](https://www.nps.gov/jotr/index.htm) | [NPS](https://www.nps.gov/common/uploads/structured_data/94F024A4-05F0-4ACB-7B582DD407B1118C.jpg) |
| `katm.jpg` | [Katmai · Alaska](https://www.nps.gov/katm/index.htm) | [NPS / David Jacob](https://www.nps.gov/common/uploads/structured_data/3C7A32DB-1DD8-B71B-0B37F66E9D0832AF.jpg) |
| `kaww.jpg` | [Katahdin Woods and Waters · Maine](https://www.nps.gov/kaww/index.htm) | [NPS / Gin Majka](https://www.nps.gov/common/uploads/structured_data/9D0715EF-042C-57C5-06DD61308B506587.jpg) |
| `keaq.jpg` | [Kenilworth Aquatic Gardens · DC](https://www.nps.gov/keaq/index.htm) | [NPS / Miguel A. Marquez](https://www.nps.gov/common/uploads/structured_data/3C819F7C-1DD8-B71B-0BE9077BC0E39492.jpg) |
| `kefj.jpg` | [Kenai Fjords · Alaska](https://www.nps.gov/kefj/index.htm) | [NPS](https://www.nps.gov/common/uploads/structured_data/707B3E46-E078-CB22-F6E71AECC2292518.jpg) |
| `kova.jpg` | [Kobuk Valley · Alaska](https://www.nps.gov/kova/index.htm) | [NPS](https://www.nps.gov/common/uploads/structured_data/3C7A1214-1DD8-B71B-0B00D823BD9BF4CF.jpg) |
| `labe.jpg` | [Lava Beds · California](https://www.nps.gov/labe/index.htm) | [NPS / Jesse Barden](https://www.nps.gov/common/uploads/structured_data/3C820997-1DD8-B71B-0BE5E2D0E26D90F0.jpg) |
| `lacl.jpg` | [Lake Clark · Alaska](https://www.nps.gov/lacl/index.htm) | [NPS / Kara Lewandowski](https://www.nps.gov/common/uploads/structured_data/C521C4DB-C6CB-EB6B-242225CB76BAB42E.jpg) |
| `lake.jpg` | [Lake Mead · AZ & NV](https://www.nps.gov/lake/index.htm) | [NPS / Andrew Cattoir](https://www.nps.gov/common/uploads/structured_data/3C79D292-1DD8-B71B-0B9A850B0D5AAAFC.jpg) |
| `lavo.jpg` | [Lassen Volcanic · California](https://www.nps.gov/lavo/index.htm) | [NPS](https://www.nps.gov/common/uploads/structured_data/3C873B2E-1DD8-B71B-0B28C044BC4B9DC6.jpg) |
| `liri.jpg` | [Little River Canyon · Alabama](https://www.nps.gov/liri/index.htm) | [NPS](https://www.nps.gov/common/uploads/structured_data/8C2C932C-AFF7-707D-50B174C49A9C47F3.jpg) |
| `maca.jpg` | [Mammoth Cave · Kentucky](https://www.nps.gov/maca/index.htm) | [NPS / J. Cooper](https://www.nps.gov/common/uploads/structured_data/3476DF29-F328-D20D-870DDD741773BB12.jpg) |
| `meve.jpg` | [Mesa Verde · Colorado](https://www.nps.gov/meve/index.htm) | [NPS](https://www.nps.gov/common/uploads/structured_data/3C7C0089-1DD8-B71B-0BC397BA671C0616.jpg) |
| `moja.jpg` | [Mojave · California](https://www.nps.gov/moja/index.htm) | [NPS](https://www.nps.gov/common/uploads/structured_data/A2751C78-ACB9-A19B-D7946503414E34AE.jpg) |
| `mora.jpg` | [Mount Rainier · Washington](https://www.nps.gov/mora/index.htm) | [NPS / K. Loving](https://www.nps.gov/common/uploads/structured_data/3C7C6A93-1DD8-B71B-0BA75B16C5FA3690.jpeg) |
| `muwo.jpg` | [Muir Woods · California](https://www.nps.gov/muwo/index.htm) | [NPS / Jace Ritchey](https://www.nps.gov/common/uploads/structured_data/7961FEFE-AD2A-61A1-2CB953E4FDBD749D.jpg) |
| `nabr.jpg` | [Natural Bridges · Utah](https://www.nps.gov/nabr/index.htm) | [NPS / Jacob W. Frank](https://www.nps.gov/common/uploads/structured_data/3C7F0B3F-1DD8-B71B-0B8A0FBA0B28DD66.jpg) |
| `neri.jpg` | [New River Gorge · West Virginia](https://www.nps.gov/neri/index.htm) | [NPS / Louise McLaughlin](https://www.nps.gov/common/uploads/structured_data/3C7E8F1F-1DD8-B71B-0B03B737CD7AE489.jpg) |
| `noat.jpg` | [Noatak · Alaska](https://www.nps.gov/noat/index.htm) | [NPS](https://www.nps.gov/common/uploads/structured_data/3C7A1B02-1DD8-B71B-0B9517B26267D5D2.jpg) |
| `noca.jpg` | [North Cascades · Washington](https://www.nps.gov/noca/index.htm) | [NPS / T. Baldwin](https://www.nps.gov/common/uploads/structured_data/3C7A5FF6-1DD8-B71B-0BAAFB88D0A3DC08.jpg) |
| `npsa.jpg` | [National Park of American Samoa](https://www.nps.gov/npsa/index.htm) | [NPS / Eymard Bangcoro](https://www.nps.gov/common/uploads/structured_data/3C84F8DB-1DD8-B71B-0BD434E17818331B.jpg) |
| `olym.jpg` | [Olympic · Washington](https://www.nps.gov/olym/index.htm) | [NPS](https://www.nps.gov/common/uploads/structured_data/3C7B1A8C-1DD8-B71B-0B15D930BD8214F5.jpg) |
| `orpi.jpg` | [Organ Pipe Cactus · Arizona](https://www.nps.gov/orpi/index.htm) | [NPS](https://www.nps.gov/common/uploads/structured_data/3C7EB5D4-1DD8-B71B-0B8593382BE0A36F.jpg) |
| `ozar.jpg` | [Ozark National Scenic Riverways · Missouri](https://www.nps.gov/ozar/index.htm) | [NPS](https://www.nps.gov/common/uploads/structured_data/3C81882B-1DD8-B71B-0BB6270ECBB772DC.jpg) |
| `pais.jpg` | [Padre Island · Texas](https://www.nps.gov/pais/index.htm) | [NPS](https://www.nps.gov/common/uploads/structured_data/F7C767DB-BA6D-C805-366B872B0E9445E3.jpg) |
| `pefo.jpg` | [Petrified Forest · Arizona](https://www.nps.gov/pefo/index.htm) | [NPS](https://www.nps.gov/common/uploads/structured_data/3C85CBE9-1DD8-B71B-0B8A5549DD3F55D1.jpg) |
| `pinn.jpg` | [Pinnacles · California](https://www.nps.gov/pinn/index.htm) | [NPS / Katherine Fielding](https://www.nps.gov/common/uploads/structured_data/9CCA8ED3-ABB9-CB69-EF4B32F2ADACEC47.jpeg) |
| `piro.jpg` | [Pictured Rocks · Michigan](https://www.nps.gov/piro/index.htm) | [NPS](https://www.nps.gov/common/uploads/structured_data/BC84D110-A451-DCE0-899B64F2F7CCA96E.jpg) |
| `pore.jpg` | [Point Reyes · California](https://www.nps.gov/pore/index.htm) | [NPS / A. Goldston/NMFS Permit No. 21425](https://www.nps.gov/common/uploads/structured_data/8C41E82B-A9C2-A597-713FCA31BF28872E.jpg) |
| `rabr.jpg` | [Rainbow Bridge · Utah](https://www.nps.gov/rabr/index.htm) | [NPS / Brent & Dawn Davis](https://www.nps.gov/common/uploads/structured_data/038BAF55-C535-839D-A5CAD33C02524DDC.jpg) |
| `redw.jpg` | [Redwood · California](https://www.nps.gov/redw/index.htm) | [NPS / Steve Olson](https://www.nps.gov/common/uploads/structured_data/98AB42C2-DA60-0419-1B3E6D4BBFD27027.jpg) |
| `romo.jpg` | [Rocky Mountain · Colorado](https://www.nps.gov/romo/index.htm) | [NPS](https://www.nps.gov/common/uploads/structured_data/087AEBFC-ABDD-DA6D-B4FFD3E1904DB138.jpg) |
| `sagu.jpg` | [Saguaro · Arizona](https://www.nps.gov/sagu/index.htm) | [NPS](https://www.nps.gov/common/uploads/structured_data/3C85873C-1DD8-B71B-0BA5D81599611142.jpg) |
| `seki.jpg` | [Kings Canyon · California](https://www.nps.gov/seki/index.htm) | [NPS / Rick Cain](https://www.nps.gov/common/uploads/structured_data/3C7A250B-1DD8-B71B-0BCF61A89A8B2970.jpg) |
| `shen.jpg` | [Shenandoah · Virginia](https://www.nps.gov/shen/index.htm) | [NPS / Brett Raeburn](https://www.nps.gov/common/uploads/structured_data/F70EB558-FEEB-0922-298AAABDAD9987CD.jpg) |
| `slbe.jpg` | [Sleeping Bear Dunes · Michigan](https://www.nps.gov/slbe/index.htm) | [NPS](https://www.nps.gov/common/uploads/structured_data/FE0D1CEF-9466-CDC6-A6A653182170C3EC.jpg) |
| `sucr.jpg` | [Sunset Crater Volcano · Arizona](https://www.nps.gov/sucr/index.htm) | [NPS / Elliot Schultz](https://www.nps.gov/common/uploads/structured_data/3C7E2CE7-1DD8-B71B-0BC3228821F6DBEE.jpg) |
| `tapr.jpg` | [Tallgrass Prairie · Kansas](https://www.nps.gov/tapr/index.htm) | [NPS](https://www.nps.gov/common/uploads/structured_data/3C79A80D-1DD8-B71B-0B4393C9BEF437B3.jpg) |
| `thro.jpg` | [Theodore Roosevelt · North Dakota](https://www.nps.gov/thro/index.htm) | [NPS / Roland and Lisa Honeyman](https://www.nps.gov/common/uploads/structured_data/3C7941B3-1DD8-B71B-0B9F03744B164B38.jpg) |
| `vall.jpg` | [Valles Caldera · New Mexico](https://www.nps.gov/vall/index.htm) | [NPS / Corey Lycopolus](https://www.nps.gov/common/uploads/structured_data/6B364C0D-CAE9-81A2-F8F113278985BE67.jpeg) |
| `viis.jpg` | [Virgin Islands · St. John](https://www.nps.gov/viis/index.htm) | [NPS](https://www.nps.gov/common/uploads/structured_data/1F0534AF-91EB-443B-41760F790BE42778.jpg) |
| `voya.jpg` | [Voyageurs · Minnesota](https://www.nps.gov/voya/index.htm) | [NPS / Daniel Dendler](https://www.nps.gov/common/uploads/structured_data/31EDB5D6-FA28-880B-80068EB62E6C86CC.jpg) |
| `whis.jpg` | [Whiskeytown · California](https://www.nps.gov/whis/index.htm) | [NPS](https://www.nps.gov/common/uploads/structured_data/DE2661D6-DC20-0B51-196FA97ADAD17674.jpg) |
| `whsa.jpg` | [White Sands · New Mexico](https://www.nps.gov/whsa/index.htm) | [NPS](https://www.nps.gov/common/uploads/structured_data/3C7FE691-1DD8-B71B-0B21F94DBD31A965.jpg) |
| `wica.jpg` | [Wind Cave · South Dakota](https://www.nps.gov/wica/index.htm) | [NPS](https://www.nps.gov/common/uploads/structured_data/3DDEBDBA-0714-8856-F59E16D2DB6FCB4B.jpg) |
| `wrst.jpg` | [Wrangell–St. Elias · Alaska](https://www.nps.gov/wrst/index.htm) | [NPS / Neal Herbert](https://www.nps.gov/common/uploads/structured_data/3C7AAD63-1DD8-B71B-0BCE10FFD741A687.jpg) |
| `wupa.jpg` | [Wupatki · Arizona](https://www.nps.gov/wupa/index.htm) | [NPS](https://www.nps.gov/common/uploads/structured_data/4B7C499B-FF4E-BAA4-56CFABC57B8F6E17.jpg) |
| `yell.jpg` | [Yellowstone · ID, MT & WY](https://www.nps.gov/yell/index.htm) | [NPS / Jim Peaco](https://www.nps.gov/common/uploads/structured_data/3C7D5920-1DD8-B71B-0B83F012ED802CEA.jpg) |
| `yose.jpg` | [Yosemite · California](https://www.nps.gov/yose/index.htm) | [NPS / Bob Roney](https://www.nps.gov/common/uploads/structured_data/3C84C6CF-1DD8-B71B-0B1C7CB883AA8FB1.jpg) |
| `yuch.jpg` | [Yukon–Charley Rivers · Alaska](https://www.nps.gov/yuch/index.htm) | [NPS / Josh Spice](https://www.nps.gov/common/uploads/structured_data/576A1897-A20F-B183-CE6A8AB15207E519.jpg) |
| `zion.jpg` | [Zion · Utah](https://www.nps.gov/zion/index.htm) | [NPS](https://www.nps.gov/common/uploads/structured_data/68ED8C2C-A9D3-90B2-BBC96E7A21BC3744.jpg) |
