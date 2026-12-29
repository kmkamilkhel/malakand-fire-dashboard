"use strict";
function notesHTML(F, L0, B0) {
  const rows = F.sensors.map(s => `<tr><td>${s.name}</td><td>${s.name === "MODIS" ? "about 1 km" : "375 m"}</td><td>${s.first}</td><td>${s.lastDetection}</td><td>${s.lastData || "download not yet run"}</td></tr>`).join("");
  const link = (u, t) => `<a href="${u}" target="_blank" rel="noopener">${t}</a>`;
  return `
<section><h2>What the points mean</h2><ul>
<li>A point is the centre of a satellite pixel in which at least one fire or other hot spot was detected. It is not the exact fire position.</li>
<li><b>Detections are not burned area.</b> Burned area is a separate product and has its own chart. Detections are also not a count of separate fires: one large fire can give many points over several overpasses, and one point can hold several small fires.</li>
<li>Fire causes are not known from these data. Crop residue burning, forest fire and other vegetation burning are not separated.</li></ul></section>

<section><h2>Why fires can be missed</h2><ul>
<li>The satellite passes only a few times a day. A fire that starts and ends between passes is not seen.</li>
<li>Cloud, heavy smoke and dense tree canopy can hide a fire. Steep valleys can also block the view.</li>
<li>Small or cool fires may be below the detection limit. No detection does not prove that there was no fire.</li>
<li>Satellite outages leave gaps. S-NPP had outages in April, July and August 2026.</li></ul></section>

<section><h2>Comparing sensors and years</h2>
<div class="scroll"><table><thead><tr><th>Sensor</th><th>Pixel</th><th>First detection here</th><th>Last detection here</th><th>Data available to</th></tr></thead><tbody>${rows}</tbody></table></div><ul>
<li>The sensors see many of the same fires, so their counts must not be added together. The dashboard shows one sensor at a time.</li>
<li>VIIRS (S-NPP, NOAA-20, NOAA-21) detects smaller fires than MODIS. A change of sensor is not a change in fire activity.</li>
<li><b>NASA ended S-NPP fire data on 2 November 2026</b> and Terra observations on 1 December 2026. MODIS now comes from Aqua only and has lost its morning pass, so MODIS counts after that date are not comparable with earlier years. Use NOAA-20 or NOAA-21 for present fires.</li>
<li>MODIS had mainly one satellite (Terra) until Aqua joined in mid-2002. The S-NPP record starts on 20 January 2012 and NOAA-20 on 1 April 2018.</li>
<li>All standard MODIS records in FIRMS are Collection 6.1, as ${link("https://forum.earthdata.nasa.gov/viewtopic.php?t=8461", "confirmed by the FIRMS team")}. The records here carry the version label 6.03 up to December 2022 and 61.03 from January 2023; the two labels do not mean two collections.</li>
<li>Year-to-year differences also reflect cloud and overpass conditions. The charts are descriptive and are not a trend test.</li></ul></section>

<section><h2>Burned area</h2><ul>
<li>Source: NASA MCD64A1 Collection 6.1, 500 m, monthly, ${B0.first} to ${B0.last}. A pixel counts as fully burned (${(100 * B0.km2).toFixed(1)} ha) when it is mapped as burned, and it counts again if it is mapped in another month.</li>
<li>Small and patchy burns, common in terraced and forested valleys, are often not mapped. The totals are therefore indicative and probably low. A year with zero is not proof that nothing burned.</li>
<li>Burned area does not change with the sensor or confidence filter, because it is an independent product. Both MODIS satellites contributed to it; Terra stopped on 1 December 2026.</li></ul></section>

<section><h2>Fire events</h2><ul>
<li>Source: a global dataset that groups VIIRS S-NPP detections into single fires (Su, 2026, version of 5 August 2026), March 2012 to December 2025. Events are placed in the tehsil where the first detections were seen.</li>
<li>Event size is the area of the detected fire pixels. It is not a surveyed burn scar and can be smaller or larger than the true area.</li>
<li>One real fire can be split into several events, and neighbouring fires can be joined. The accompanying ${link("https://doi.org/10.5194/essd-2026-387", "paper")} was still under review when this page was made.</li>
<li>Of the ${EVENTS.length} events, ${EVENTS.filter(e => e[8] & 1).length} have fewer than 5 fire pixels. The dataset marks these as weakly supported. They are shown here, but the list of largest events contains the larger ones.</li></ul></section>

<section><h2>Burn in satellite images</h2><ul>
<li>For each fire event, images from before and after the fire were compared with a burn index (dNBR): Sentinel-2 where enough images exist from 2018, Landsat for the other fires.</li>
<li>"Burn seen" means that the share of the fire area with dNBR of 0.10 or more is higher than at almost all similar places without fire (95 of 100, for the same sensor and season), and higher than at each comparison place of that fire. This keeps seasonal drying of the vegetation from counting as a burn.</li>
<li>Of the ${EVENTS.length} events, ${EVENTS.filter(e => e[10] === 1).length} show a burn, ${EVENTS.filter(e => e[10] === 2).length} do not and ${EVENTS.filter(e => !e[10]).length} have no clear image. About 3 to 4 of 100 comparison places without fire also passed the rule. The number of fires with a burn changes to 428 with a looser limit (90 of 100) and to 259 with a stricter one (99 of 100).</li>
<li><b>"No burn seen" is not a false detection.</b> Small fires, light surface fires under trees and quick regrowth can hide a burn. In Bar Swat, Lower Chitral and Upper Dir fewer than half of the fires with clear images show one.</li>
<li>The limits have not been checked in the field yet. Images: Copernicus Sentinel-2 and USGS Landsat Collection 2.</li></ul></section>

<section><h2>Elevation zones and tehsils</h2><ul>
<li>Elevation is read at the pixel centre from the Copernicus DEM (100 m mean). In steep terrain a 375 m pixel can span several hundred metres of height, so detections near a zone limit are uncertain.</li>
<li>Zone names (scrub, chir pine, temperate, subalpine) describe the usual vegetation belt of the Division. They do not identify the vegetation that burned.</li>
<li>A pixel centre close to a tehsil border may belong to a fire on the other side of it.</li></ul></section>

<section><h2>Data choices</h2><ul>
<li>The default is VIIRS S-NPP with nominal and high confidence, because it is the longest 375 m record. Low-confidence detections are often linked to sun glint or weak signals.</li>
<li>MODIS confidence is given in percent: below 30 is low, 30 to 79 nominal, 80 and above high.</li>
<li>Detections that NASA marks as another type (for example a static heat source) are removed. Near-real-time records have no type and are kept; they are provisional and are replaced when the standard product is released.</li>
<li>Dates and times are UTC. Pakistan time is UTC + 5 hours, so an early morning pass falls on the previous UTC day.</li></ul></section>

<section><h2>Land cover</h2><ul>
<li>ESA WorldCover 2021, 10 m. Each detection gets the class that covers most of its pixel, using the pixel size reported by FIRMS. The share is shown when a point is clicked.</li>
<li>The burning vegetation may belong to a smaller class in the same pixel. A pixel of "mainly tree cover" is not proof of a forest fire.</li>
<li>The map shows 2021 only. Land cover may have been different in earlier or later years.</li>
<li>Tree cover includes orchards and planted trees. The map picture is simplified to about 150 m.</li></ul></section>

<section><h2>Districts</h2><ul>
<li>Source: OCHA administrative boundaries of Pakistan (COD-AB v01, valid 9 September 2022). Outlines are simplified for display; detections are assigned with the full-detail boundaries.</li>
<li>Swat and Bar Swat (Upper Swat) are separated by tehsil: Khwazakhela, Bahrain with Kalam, and Matta form Bar Swat. This agrees with the division notified on 27 January 2026, as ${link("https://www.thenews.pk/print/1395600-bar-swat-notified-as-separate-district", "reported by The News")}. The present districts are applied to all years.</li>
<li>Central Dir is not shown separately. The mapped areas of Bajaur, Lower Chitral and Shangla differ from the published census areas by more than 5 percent.</li>
<li>The boundaries are for display and do not imply any official position.</li></ul></section>

<section><h2>Sources</h2><ul>
<li>${link("https://firms.modaps.eosdis.nasa.gov/", "NASA FIRMS")} active fire data: MODIS standard product MCD14ML, Collection 6.1 (doi:10.5067/FIRMS/MODIS/MCD14ML), VIIRS 375 m Collection 2 for S-NPP, NOAA-20 and NOAA-21. ${link("https://www.earthdata.nasa.gov/data/tools/firms/faq", "FIRMS questions and answers")}. We acknowledge the use of data from NASA's FIRMS (https://earthdata.nasa.gov/firms), part of NASA's Earth Science Data and Information System (ESDIS).</li>
<li>${link("https://www.earthdata.nasa.gov/news/blog/transitioning-from-suomi-npp-viirs-omps-what-firms-users-need-know", "End of S-NPP data in FIRMS")} and ${link("https://www.earthdata.nasa.gov/news/blog/transitioning-away-from-modis-terra-firms", "end of Terra MODIS")}</li>
<li>${link("https://doi.org/10.5067/MODIS/MCD64A1.061", "NASA MCD64A1 v061")} burned area. ${link("https://doi.org/10.5281/zenodo.21807914", "Su (2026), fire events")}, CC BY 4.0, subset for the Division. Terrain and elevation: Copernicus DEM GLO-30, produced using Copernicus WorldDEM-30 &copy; DLR e.V. 2010-2014 and &copy; Airbus Defence and Space GmbH 2014-2018, provided under COPERNICUS by the European Union and ESA; all rights reserved.</li>
<li>${link("https://data.humdata.org/dataset/cod-ab-pak", "OCHA COD-AB Pakistan")}, CC BY-IGO, modified. ${link("https://esa-worldcover.org/", "ESA WorldCover 2021 v200")}, CC BY 4.0, &copy; ESA WorldCover project 2021, contains modified Copernicus Sentinel data (2021) processed by the ESA WorldCover consortium. Map software: Leaflet.</li></ul></section>`;
}
