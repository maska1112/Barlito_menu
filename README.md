# Tedenski jedilnik — priprava menijev in izvoz PDF

Preprost program za enkratni vnos tedenskega menija in izvoz treh vrst PDF dokumentov:
1. **Oblikovani meni v slovenščini** (*Dnevna ponudba*)
2. **Oblikovani meni v angleščini** (*Daily Menu*)
3. **Preprost slovenski PDF za e-pošto** (čist seznam jedi brez logotipa)

## Zagon programa

V mapi projekta zaženite:

```bash
./start.sh
```

ali neposredno:

```bash
python3 -m uvicorn backend.app:app --host 127.0.0.1 --port 8000
```

Nato v brskalniku odprite: **http://127.0.0.1:8000**

## Funkcionalnosti

- Enkratni vnos jedi (slovenščina, angleščina, kategorija: juha / glavna jed / sladica, neobvezna cena).
- Uvoz menija iz Excel datoteke (`.xlsx` ali `.csv`) ter prenos vzorčne Excel datoteke.
- Shranjevanje in ponovno odpiranje tedenskih menijev.
- Nastavitve časa ponudbe, podatkov podjetja (drobno besedilo pri dnu) in nalaganje logotipa.
- Izbira poljubne kombinacije kategorij pred vsakim izvozom PDF.
- Opozorila pred izvozom za prazna imena jedi in manjkajoče angleške prevode.

