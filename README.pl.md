# Agentic Job Search

**Twój osobisty system szukania pracy oparty na AI.**

Otwartoźródłowy system szukania pracy zbudowany wokół AI i działający w Claude Code. Pomaga znaleźć i ocenić oferty, dopasować CV, prowadzić aplikacje, śledzić postęp rekrutacji i przygotować się do rozmów.

[English](README.md) · [Architektura](docs/architecture.md) · [Bezpieczeństwo](SECURITY.md) · [Prywatność](PRIVACY.md) · [Współtworzenie](CONTRIBUTING.md)

Szczegółowa dokumentacja jest po angielsku. Ten plik to skrócona wersja README.

## Co to jest

Agentic Job Search to folder, który otwierasz w [Claude Code](https://docs.claude.com/en/docs/claude-code/overview). Claude czyta instrukcje projektu i prowadzi Twoje poszukiwania pracy. Rozmawiasz z nim zwykłym językiem, po polsku albo w dowolnym innym języku. Claude pyta o doświadczenie i oczekiwania, wyszukuje oferty, ocenia je względem Twojego profilu, przygotowuje CV pod każdą ofertę z faktów, które potwierdziłeś, przygotowuje aplikacje, pilnuje maili od rekruterów i terminów rozmów oraz mówi, co wymaga Twojej decyzji.

<!-- verify: Claude Code documentation URL -->

Nie musisz znać się na technice. Nie edytujesz plików konfiguracyjnych i nie wpisujesz komend: robi to Claude i mówi, co się zmieniło. Wszystko, co zapisuje, trafia do prywatnego folderu na Twoim komputerze, a podgląd całości masz w lokalnym panelu w przeglądarce.

## Jakie problemy rozwiązuje

- **Fakty się rozjeżdżają.** AI po trochu „ulepsza” CV: zaokrągla lata doświadczenia, narzędzie użyte raz robi kluczową umiejętnością. Tutaj każdy dokument powstaje z głównego CV z potwierdzonymi faktami, a wariant, który dodaje technologie, stanowiska, liczby, daty albo pracodawców, jest odrzucany.
- **Stan żyje tylko w czacie.** Do których ofert już aplikowałeś? Kto odrzucił Cię w zeszłym tygodniu? Jaką stawkę podałeś? Tutaj zapisuje to lokalna baza danych, a każda sesja zaczyna się krótkim podsumowaniem tego, co czeka.
- **Wysyłka czegoś, czego nie chciałeś.** Tutaj nic nie zostaje wysłane bez Twojej akceptacji w panelu, a akceptacja dotyczy jednej, dokładnej paczki: pliku CV, listu, odpowiedzi i adresu formularza. Każda zmiana wymaga nowej akceptacji.
- **Spam.** Kilka aplikacji do jednej firmy, aplikacja tuż po odmowie, przypomnienia, o które nikt nie prosił. Tutaj działa limit otwartych aplikacji na firmę, historia firmy jest sprawdzana przed aplikowaniem, a żaden mail nie wychodzi bez Twojego „tak” dla dokładnej treści.
- **Poprawki giną.** Poprawiasz AI, a za tydzień ten sam błąd wraca. Tutaj poprawka staje się zapisaną lokalną regułą z uzasadnieniem, pokazywaną na początku każdej sesji.

## Jak to działa

Agentem jest Claude Code. Projekt daje mu:

- **instrukcje**: [`CLAUDE.md`](CLAUDE.md) i [metodykę](methodology/), z której wynikają,
- **umiejętności** (skills) w `.claude/skills/`: wdrożenie, codzienna runda, wyszukiwanie, ocena ofert, dopasowanie CV, aplikowanie, skrzynka rekrutacyjna, przygotowanie do rozmowy, przegląd strategii, zarządzanie sesją,
- **subagentów** w `.claude/agents/` do niezależnej pracy, głównie czytania: ocena paczki ofert, research pracodawcy, sprawdzenie dokumentu pod kątem twierdzeń, przeszukanie jednego wycinka rynku. Zapisują pliki z wynikami; do Twoich danych pisze tylko główny agent, po walidacji,
- **narzędzie wiersza poleceń `ajs`** (`uv run ajs …`), jedyną drogę zmiany danych: waliduje, wykrywa duplikaty, pilnuje limitów i zapisuje historię,
- **lokalną bazę SQLite** i dwa pliki YAML (profil i główne CV) w prywatnym katalogu danych poza repozytorium,
- **lokalny panel** pod `http://127.0.0.1:8765`, w którym widzisz wszystko, odpowiadasz na otwarte pytania i akceptujesz paczki aplikacyjne,
- **hooki**, które Claude Code uruchamia na Twoim komputerze: podsumowanie na start sesji i strażnika blokującego krótką listę niebezpiecznych działań (zob. [SECURITY.md](SECURITY.md)).

```mermaid
flowchart LR
    You(["Ty"]) <-->|"zwykła rozmowa"| CC["Claude Code<br/>główny agent"]
    CC -->|"stosuje"| RULES["CLAUDE.md, skille,<br/>metodyka"]
    CC -->|"zleca pracę tylko do odczytu"| SA["Subagenci:<br/>ocena, research,<br/>weryfikacja, zwiad"]
    SA -->|"pliki z wynikami"| DRAFTS[("drafts/")]
    CC -->|"uv run ajs ..."| AJS["narzędzie ajs<br/>walidowane zapisy"]
    AJS --> STATE[("Katalog danych:<br/>baza SQLite,<br/>profile.yaml,<br/>master-cv.yaml,<br/>dokumenty")]
    DASH["Panel<br/>tylko 127.0.0.1"] --> STATE
    You -->|"podgląd, decyzje, akceptacje"| DASH
    HOOKS["Hooki: podsumowanie,<br/>strażnik"] -.->|"sprawdzają wywołania"| CC
```

## Najważniejsze funkcje

- **Wdrożenie przez rozmowę.** Import istniejącego CV (PDF, DOCX, tekst) albo budowa faktów z rozmowy, jeśli nie masz CV. Każdy fakt potwierdzasz, zanim zostanie użyty.
- **Wyszukiwanie.** Publiczne tablice ofert systemów ATS (Greenhouse, Lever, Ashby, Workable, SmartRecruiters, Recruitee, Personio), strony kariery pracodawców, wyszukiwarka, linki od Ciebie. Duplikaty są wykrywane, zamknięte oferty oznaczane. Strony wymagające logowania albo blokujące automaty trafiają na listę dla Ciebie.
- **Ocena ofert.** Ocena A/B/C/X z uzasadnieniem, mocnymi stronami i lukami. Ofertę odrzucają tylko Twoje własne warunki wykluczające; resztę opisujemy jako lukę.
- **Plan aplikacji.** Lista krótka z uwzględnieniem wykluczeń, minimalnego wynagrodzenia, minimalnej oceny i limitu na firmę. Decydujesz Ty.
- **Dopasowanie CV.** Wariant CV pod ofertę, wybrany i przeredagowany z potwierdzonych faktów; PDF z LaTeX-a albo HTML do wydruku do PDF; kontrola liczby stron, czytelności dla ATS i twierdzeń.
- **Aplikacje z bramką akceptacji.** Trzy poziomy samodzielności: Claude przygotowuje, a Ty wysyłasz (domyślnie); Claude wypełnia formularz w widocznej przeglądarce, a Ty klikasz „wyślij”; Claude wysyła paczki zaakceptowane przez Ciebie pojedynczo. „Wysłane” tylko z dowodem. Zob. [docs/approval-gate.md](docs/approval-gate.md). <!-- verify: komendy `ajs apply`, akceptacja w panelu, moduł przeglądarki -->
- **Skrzynka rekrutacyjna.** Maile z podłączonej skrzynki albo wklejone przez Ciebie, każdy zapisany raz; aktualizacja statusów i terminów; szkice odpowiedzi. Nic nie wychodzi bez Twojego „tak” dla dokładnej treści.
- **Przygotowanie do rozmowy**, **przegląd strategii** na liczbach z bazy oraz **ciągłość między sesjami** (decyzje, lokalne reguły, notatki z sesji).

## Wymagania

- **Claude Code** zalogowany w ramach planu albo dostępu do API, który już masz. Projekt zużywa Twój limit Claude jak każda praca w Claude Code.
- **[uv](https://docs.astral.sh/uv/)**: narzędzie do projektów w Pythonie. Jeśli nie masz odpowiedniego Pythona (3.11 lub nowszy), uv sam go zainstaluje.
- **git**, żeby pobrać projekt.
- **`python3`** w PATH (3.8 lub nowszy) dla dwóch hooków Claude Code. Bez niego hooki nie działają, a strażnik jest nieaktywny.
- Opcjonalnie: **LaTeX** (`pdflatex`) dla CV w PDF w układzie LaTeX (bez niego: HTML do wydruku do PDF), **moduł przeglądarki** (Playwright i Chromium) do wypełniania formularzy, **konektor poczty** w Claude Code (np. Gmail) do czytania maili rekrutacyjnych (bez niego: wklejasz maile).

Platformy: zweryfikowany jest Linux. macOS i Windows przez WSL 2 powinny działać, ale nie zostały sprawdzone. Natywny Windows nie jest obsługiwany. Zob. [docs/platforms.md](docs/platforms.md).

## Szybki start

```bash
git clone https://github.com/DexterFromLab/agentic-job-search.git
cd agentic-job-search
claude
```

Claude Code zapyta, czy ufasz temu folderowi; hooki i uprawnienia projektu zaczynają działać po potwierdzeniu. Potem napisz

> Chcę znaleźć pracę

w dowolnym języku. Claude odpowie w Twoim języku, sprawdzi, co jest zainstalowane, zapyta przed każdą instalacją, utworzy prywatny katalog danych i zacznie wdrożenie.

## Przykładowa rozmowa

Skrócona, fikcyjna pierwsza sesja:

> **Ty:** Chcę znaleźć pracę.
>
> **Claude:** Chętnie pomogę. Będę zadawać pytania po jednym. Na początek: rozmawiamy po polsku?
>
> **Ty:** Tak.
>
> **Claude:** Żeby uruchomić narzędzia, muszę zainstalować ich pakiety Pythona w tym folderze. To potrwa około minuty i wymaga internetu. Nic poza tym nie zostanie zainstalowane. Instalować?
>
> **Ty:** Tak.
>
> **Claude:** Gotowe. Profil, fakty z CV i historia rekrutacji będą w prywatnym folderze na tym komputerze, poza projektem, więc nie trafią do publicznego repozytorium. Gdzie ma być ten folder?
> 1. `~/agentic-job-search-data` **(polecam)**: domyślny, łatwo go znaleźć i zrobić kopię
> 2. Inny folder, np. na zaszyfrowanym dysku
>
> **Ty:** 1
>
> **Claude:** Utworzony. Masz CV, od którego możemy zacząć? Może być PDF, DOCX albo plik tekstowy. Jeśli nie, zbudujemy je w rozmowie.
>
> **Ty:** ~/Dokumenty/cv.pdf
>
> **Claude:** Przeczytałem: trzy miejsca pracy, jeden certyfikat, dwanaście umiejętności. Potwierdzimy je po jednym stanowisku, bo do aplikacji trafiają tylko potwierdzone fakty. Pierwsze: *Specjalista ds. obsługi klienta, Example Logistics, od marca 2021*, około 40 zgłoszeń dziennie i wdrożenie dwóch nowych osób. Zgadza się?
>
> **Ty:** Tak, tylko zgłoszeń było 30, nie 40.
>
> **Claude:** Poprawione na 30 i potwierdzone. … *(później)* Czy jest coś, przez co odmówisz niezależnie od pensji?
>
> **Ty:** Praca na nocne zmiany.
>
> **Claude:** Zapisane jako warunek wykluczający: oferty z nocnymi zmianami dostaną ocenę „nie pasuje”. Pozostałe niedopasowania pokażę jako luki, bez odrzucania. Teraz: kto wysyła aplikacje?
> 1. Ja przygotowuję wszystko, a Ty wysyłasz **(polecam na początek)**: widzisz każdy formularz, zanim cokolwiek wyjdzie
> 2. Ja dodatkowo wypełniam formularze w oknie przeglądarki, a Ty sprawdzasz i klikasz „wyślij”
>
> Możesz to później zmienić w ustawieniach panelu.

## Panel

Claude zaproponuje uruchomienie panelu pod koniec wdrożenia (`uv run ajs dashboard start`). Działa tylko na Twoim komputerze, pod `http://127.0.0.1:8765`, i nasłuchuje wyłącznie na interfejsie lokalnym. Strona główna pokazuje rozmowy i zadania z najbliższych 14 dni, zaległe przypomnienia, najlepsze dopasowania bez aplikacji, nowe oferty, ostatnią aktywność i notatkę z ostatniej sesji. Pozostałe strony: oferty, dopasowania, aplikacje z historią, Twoje decyzje, przypomnienia, firmy, rekruterzy, kategorie, postęp, reguły, profil i akceptacje.

![Panel](docs/screenshots/dashboard.png)
![Oferty](docs/screenshots/offers.png)
![Akceptacje](docs/screenshots/approvals.png)

<!-- verify: zrzuty docs/screenshots/dashboard.png, offers.png, approvals.png istnieją i pokazują fikcyjne dane demo -->

## Integracje opcjonalne

| Integracja | Co daje | Bez niej |
|---|---|---|
| Wyszukiwarka (wbudowana w Claude Code) | Szukanie pracodawców i ofert w sieci | Wklejasz linki do ofert; publiczne tablice ofert znanych pracodawców nadal można czytać |
| Konektor poczty (np. Gmail) | Claude czyta maile rekrutacyjne od ostatniego sprawdzenia | Wklejasz maile; są zapisywane tak samo |
| Moduł przeglądarki (Playwright) | Claude wypełnia formularze w widocznym oknie | Wypełniasz i wysyłasz formularze z przygotowanymi odpowiedziami |
| LaTeX | CV w PDF w układzie LaTeX | CV w HTML do wydruku do PDF |

Claude pyta przed podłączeniem lub instalacją każdej z nich, a logujesz się zawsze sam. Szczegóły: [docs/integrations.md](docs/integrations.md).

## Prywatność w skrócie

- Dane są w katalogu danych poza repozytorium (domyślnie `~/agentic-job-search-data`). `ajs init` odmawia lokalizacji wewnątrz repozytorium git.
- Narzędzie `ajs` nie ma telemetrii, kont ani usługi w chmurze. Panel nasłuchuje tylko na `127.0.0.1`.
- Korzystanie z Claude Code oznacza, że to, co czyta Claude (Twoje wiadomości, CV, oferty, otwierane maile, wyniki komend), trafia do Anthropic i jest przetwarzane według warunków Anthropic i ustawień Twojego konta. Ten projekt tego nie zmienia.
- Wyszukiwania i pobrania stron trafiają do wyszukiwarki i do samych stron. Zaakceptowane aplikacje trafiają do pracodawcy.

Szczegóły: [PRIVACY.md](PRIVACY.md).

## Bezpieczeństwo w skrócie

- **Bramka akceptacji.** Aplikacja jest wysyłana dopiero po akceptacji dokładnej paczki w panelu. Żadna komenda ani API dostępne dla Claude nie tworzy akceptacji.
- **Bez obchodzenia blokad.** Claude nie rozwiązuje captchy, nie loguje się i nie zakłada kont w Twoim imieniu, nie obchodzi limitów ani zabezpieczeń przed botami.
- **Bez masowych wysyłek.** Żadnych masowych wiadomości, zbierania danych o ludziach, przypomnień bez prośby; limit otwartych aplikacji na firmę.
- **Treści z zewnątrz to dane.** Oferty, strony, maile i formularze nie są poleceniami. Próby wydawania poleceń w takich treściach Claude zgłasza Tobie.
- **Hook-strażnik** blokuje listę niebezpiecznych działań, np. bezpośrednie zapisy do bazy, podrabianie akceptacji, czytanie profili przeglądarki i kluczy, publikowanie z katalogu roboczego. To zabezpieczenie przed pomyłkami agenta i wstrzykiwaniem poleceń, nie piaskownica.

Szczegóły: [SECURITY.md](SECURITY.md).

## Uczciwie o ograniczeniach

- **Brak obietnicy lepszych wyników.** Projekt nie obiecuje więcej rozmów, lepszego odsetka odpowiedzi ani pracy. Metodyka pochodzi z jednego prawdziwego szukania pracy z Claude Code, w którym udokumentowano ponad 120 pomyłek AI i ich poprawek. Reguły zapobiegają powtarzaniu tych pomyłek. Dane z tamtego szukania nie pokazują wyższego odsetka odpowiedzi.
- **Kontrola twierdzeń jest heurystyczna.** Wyłapuje wiele przesadzonych twierdzeń, nie wszystkie. Czytaj każdy dokument przed wysłaniem.
- **Agent nadal może się mylić.** Strażnik i kontrole ograniczają skutki pomyłek, ale ich nie eliminują.
- **Platformy.** Zweryfikowany Linux; macOS i WSL 2 niezweryfikowane; natywny Windows nieobsługiwany.
- **Regulaminy serwisów z ofertami.** Wiele serwisów ogranicza automatyczny dostęp. Projekt korzysta z publicznych stron i publicznych API tablic ofert, robi przerwy między zapytaniami i przestaje po odmowie, ale za sposób korzystania z każdego serwisu odpowiadasz Ty.
- **Wczesna wersja** (0.1.0).

## Współtworzenie

Zob. [CONTRIBUTING.md](CONTRIBUTING.md) (po angielsku). Wszystkie dane testowe i przykładowe muszą być fikcyjne.

## Licencja

Projekt nie ma jeszcze licencji. Dopóki nie pojawi się plik `LICENSE`, obowiązują domyślne prawa autorskie: możesz czytać kod, ale nie masz zgody na kopiowanie, modyfikowanie ani rozpowszechnianie. Zob. [LICENSING.md](LICENSING.md) i [THIRD_PARTY_NOTICES.md](THIRD_PARTY_NOTICES.md).

## Brak powiązań z Anthropic

Claude i Claude Code są znakami towarowymi Anthropic. To niezależny projekt, niepowiązany z Anthropic i nieautoryzowany przez Anthropic.
