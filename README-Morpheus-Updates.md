# Morpheus — prvi update i buduća ažuriranja

Ova verzija uvodi **Check for Updates → Download**. Prvi put se nova aplikacija ručno preuzima iz GitHub Actions, a naredne verzije možete preuzimati iz same aplikacije.

## Prva instalacija

1. Otvori GitHub Actions → Morpheus Windows EXE na `main` grani.
2. Preuzmi najnoviji uspešni `Morpheus-Windows` artefakt (prijava na GitHub je potrebna za privatni repozitorijum).
3. Raspakuj `Morpheus.exe` u lokalni folder, npr. `C:\\Morpheus`.
4. Pokreni aplikaciju. Podaci ostaju u postojećoj SQLite bazi u korisničkom folderu.

## Jednokratna konfiguracija GitHub pristupa

Repositorijum je privatan. Da bi **Check for Updates** preuzimao fajlove bez prebacivanja u pregledač, napravi **fine-grained GitHub PAT** za repozitorijum `aleksnvkvc-cell/LeadFinder`, sa minimalnim read-only pristupom `Actions: Read` i `Contents: Read`. Ne deli token ni sa kim i ne ugrađuj ga u EXE.

Primer u PowerShell-u (samo za trenutni proces):

```powershell
$env:LEADFINDER_GITHUB_TOKEN = "YOUR_READ_ONLY_TOKEN"
.\Morpheus.exe
```

Za trajnije pokretanje koristi sopstveni Windows nalog i odgovarajući zaštićeni način čuvanja tajne; token ne čuvaj u git repozitorijumu ili javnim fajlovima.

## Naredne verzije

1. Klikni **Check for Updates**.
2. Program upoređuje SHA trenutnog build-a sa novim, uspešno završenim GitHub Actions build-om na `main`.
3. Ako postoji novija verzija, potvrdi **Download**.
4. Provereni artefakt se raspakuje u `Downloads/Morpheus-Updates/Morpheus-<SHA>.exe` (umesto zamene pokrenutog programa).
5. Zatvori Morpheus, napravi rezervnu kopiju starog `Morpheus.exe`, pa ručno zameni izvršni fajl preuzetom verzijom.

Program proverava SHA-256 digest ZIP artefakta koji vraća GitHub, očekuje tačno jedan `Morpheus.exe` i proverava osnovno zaglavlje Windows EXE-a. **To nije Authenticode digitalni potpis**. Ne pokreće preuzete fajlove automatski i ne zaobilazi Windows SmartScreen.

Bez odgovarajućeg GitHub tokena otvara Actions stranicu. Ako ZIP ne sadrži digest, upoređivanje ne uspe ili je fajl neočekivan, preuzimanje se odbija.

## Izmene interfejsa

- Proširena tabela sa ciljem da najmanje **10 redova rezultata** bude istovremeno vidljivo na standardnom desktop prozoru (visina tabele podešena na 12 redova).
- Ponuda za odabranu firmu zauzima **jedan red** sa sažetkom i dugmetom `Ponuda / kontrole`; svi prethodni alati su i dalje dostupni u zasebnom prozoru.
- Zaobljene zelene linije oko tabele i kompaktne ponude.

## Testiranje

```powershell
python -m unittest discover -s tests -v
python -m compileall -q .
```

Repozitorijum: https://github.com/aleksnvkvc-cell/LeadFinder
