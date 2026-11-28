# Familieappen

Hjelpefiler til Familieappen. Hver funksjon har sin egen mappe.

**Repoet er offentlig.** Her ligger bare kode og offentlige data. Kalender, ukeplaner,
navn og annet om familien ligger i appens egen database, aldri her.

## vaer/

Henter Yr-varselet for Kjelsås fra Meteorologisk institutt (api.met.no) hver time
(`.github/workflows/vaer.yml`) og lagrer et døgnvarsel i `vaer/data/kjelsas.json`.
Familieappen leser filen herfra.

Værdata: Meteorologisk institutt / Yr, lisensiert under CC BY 4.0.
