"""Romanian texts, keyed by the English message id.

As complete as the German catalogs in ``ui_catalog`` and ``session_text``
together (``tests/test_romanian.py`` compares them). Loaded only in a Romanian
session.
"""

from __future__ import annotations

ROMANIAN: dict[str, str] = {
    # The Input page and its tabs.
    "Key repeat and layout":
        "Repetarea tastelor și aranjament",
    "Pointer speed and scrolling":
        "Viteza indicatorului și derularea",
    "Speed, tapping and gestures":
        "Viteză, atingeri și gesturi",
    "Game controller as mouse and keyboard":
        "Controler de jocuri ca mouse și tastatură",
    "Screen rotation and on-screen keyboard":
        "Rotirea ecranului și tastatura pe ecran",
    "Shortcuts of this rice and your own":
        "Comenzile rapide ale acestui rice și cele proprii",
    "Slow":
        "Lent",
    "Fast":
        "Rapid",
    "Long":
        "Lung",
    "Short":
        "Scurt",
    "Related settings":
        "Setări asociate",
    "Mouse":
        "Mouse",
    "Touchpad":
        "Touchpad",
    "Touchscreen":
        "Ecran tactil",
    "Keyboard, mouse, touchpad, controller and shortcuts":
        "Tastatură, mouse, touchpad, controler și comenzi rapide",
    "Keyboard, mouse, touchpad and controller":
        "Tastatură, mouse, touchpad și controler",
    "Set up the keyboard, mouse, touchpad and game controller":
        "Configurează tastatura, mouse-ul, touchpadul și controlerul de jocuri",
    "Input and Other Hardware":
        "Intrare și alt hardware",
    "Keyboard, mouse, controller and printers":
        "Tastatură, mouse, controler și imprimante",
    "Keyboard, mouse, controller":
        "Tastatură, mouse, controler",
    "Bluetooth and printers":
        "Bluetooth și imprimante",
    "Input Properties":
        "Proprietăți: Intrare",
    "Change the keyboard layout…":
        "Schimbă aranjamentul tastaturii…",
    "Natural scrolling (mouse and touchpad)":
        "Derulare naturală (mouse și touchpad)",
    "Restoring the inherited settings covers keyboard, mouse and touchpad together.":
        "Restaurarea setărilor moștenite se aplică împreună tastaturii, mouse-ului și touchpadului.",
    "Theme, desktop icons and terminal style": "Temă, pictograme pe birou și stilul terminalului",
    "Desktop background and daily image": "Fundalul biroului și imaginea zilei",
    "Show, hide and reset desktop widgets":
        "Afișați, ascundeți și resetați widgeturile de pe birou",
    "Taskbar & panel": "Bară și panou",
    "Bar layout, clock format and launcher options":
        "Aspectul barei, formatul orei și opțiunile lansatorului",
    "Lock screen timeout and wallpaper": "Timpul de blocare și fundalul ecranului de blocare",
    "Focus & DND": "Concentrare și Nu deranja",
    "Silence interruptions and alert rules":
        "Opriți întreruperile și stabiliți regulile de alertare",
    "Audio devices, effects and media playback": "Dispozitive audio, efecte și redare media",
    "Biometric unlock sensor enrollment": "Înregistrarea amprentei pentru deblocare",
    "Current user, avatar and password": "Utilizatorul curent, avatarul și parola",
    "About system": "Despre sistem",
    "Device, kernel and RiceBowl version": "Dispozitivul, nucleul și versiunea RiceBowl",
    "Topbar & taskbar": "Bara de sus și jos",
    "The taskbar lists your running windows. Right-click one for its window actions.":
        "Bara de activități afișează ferestrele deschise. Faceți clic dreapta pe una pentru "
        "acțiunile ferestrei.",
    "Clock format": "Formatul orei",
    "Choose the time format shown in the Phantom topbar clock.":
        "Alegeți formatul orei afișat de ceasul din bara de sus Phantom.",
    "Quick links": "Linkuri rapide",
    "Desktop widgets…": "Widgeturi de birou…",
    "Wallpaper…": "Fundal…",
    "Keyboard shortcuts…": "Comenzi rapide…",
    "Files": "Fișiere",
    "Computer": "Computer",
    "Browser": "Browser",
    "Choose either Luna, Meridian, Windows 10, or Phantom settings view":
        "Alegeți vizualizarea setărilor: Luna, Meridian, Windows 10 sau Phantom",
    "Invalid desktop icon action": "Acțiune nevalidă pentru pictogramă",
    "See Also": "Vedeți și",
    "‹  Back to categories": "‹  Înapoi la categorii",
    "Power Options": "Opțiuni de alimentare",
    "or pick a Control Panel icon": "sau alegeți o pictogramă din Panoul de control",
    "Display Properties": "Proprietăți: Ecran",
    "Sounds and Audio Devices Properties": "Proprietăți: Sunete și dispozitive audio",
    "Power Options Properties": "Proprietăți: Opțiuni de alimentare",
    "Settings": "Setări",
    "Dark mode": "Mod întunecat",
    "Find a setting": "Căutați o setare",
    "GPU mode enables smooth animations, Nvidia & Steam/Wine. Low-RAM saves ~40-60 MB RAM. "
    "Applies on next login.":
        "Modul GPU activează animațiile fluide, Nvidia și Steam/Wine. Modul RAM redus "
        "economisește ~40-60 MB de RAM. Se aplică la următoarea autentificare.",
    "Could not save the setting: {}": "Setarea nu a putut fi salvată: {}",
    "Displays, scaling, night light and arrangement":
        "Ecrane, scalare, lumină de noapte și aranjare",
    "Output, input and volume": "Ieșire, intrare și volum",
    "Notifications & actions": "Notificări și acțiuni",
    "Notification service and inbox": "Serviciul de notificări și mesajele primite",
    "Focus assist": "Asistent de concentrare",
    "Silence notification banners": "Dezactivați bannerele de notificare",
    "Power & sleep": "Alimentare și repaus",
    "Battery, screen and sleep timers": "Baterie, ecran și temporizatoare de repaus",
    "About": "Despre",
    "Device and system information": "Informații despre dispozitiv și sistem",
    "Bluetooth & other devices": "Bluetooth și alte dispozitive",
    "Printers & scanners": "Imprimante și scanere",
    "Print queues and default printer": "Cozi de imprimare și imprimanta implicită",
    "NetworkManager connections and VPN": "Conexiuni NetworkManager și VPN",
    "Background": "Fundal",
    "Desktop picture and desktop icons": "Imaginea și pictogramele de pe birou",
    "Colors": "Culori",
    "Dark mode and accent color": "Mod întunecat și culoare de accent",
    "Lockscreen": "Ecran de blocare",
    "Lock now and screen timeouts": "Blocare imediată și timpii ecranului",
    "Choose the desktop rice": "Alegeți rice-ul pentru birou",
    "Search box and window labels": "Caseta de căutare și etichetele ferestrelor",
    "Default apps": "Aplicații implicite",
    "Your info": "Informațiile dvs.",
    "Picture, account and startup programs": "Imagine, cont și programe de pornire",
    "Sign-in options": "Opțiuni de conectare",
    "Clock and time zone": "Ceas și fus orar",
    "Ease of Access": "Accesibilitate",
    "System updates": "Actualizări de sistem",
    "Display, sound, notifications, power": "Ecran, sunet, notificări, alimentare",
    "Network & Internet": "Rețea și internet",
    "Wi-Fi, VPN": "Wi-Fi, VPN",
    "Personalization": "Personalizare",
    "Background, lock screen, colors": "Fundal, ecran de blocare, culori",
    "Accounts": "Conturi",
    "Change Icon": "Schimbă pictograma",
    "RiceCooker is unavailable: ": "RiceCooker nu este disponibil: ",
    "Updates come from this computer's apt software sources through PackageKit. Installing asks "
    "for the administrator password.":
        "Actualizările provin din sursele apt ale acestui computer, prin PackageKit. La instalare "
        "se cere parola de administrator.",
    "Updates come from this computer's package manager. Installing asks for the administrator "
    "password.":
        "Actualizările provin de la managerul de pachete al acestui computer. La instalare se "
        "cere parola de administrator.",
    "Update sources: {}": "Surse de actualizare: {}",
    "No supported package manager (apt, pacman, dnf) was found on this system.":
        "Pe acest sistem nu s-a găsit niciun manager de pachete acceptat (apt, pacman, dnf).",
    "checkupdates is missing (install the pacman-contrib package). RiceCooker never runs 'pacman "
    "-Sy' to check, because a partial upgrade can break Arch Linux.":
        "checkupdates lipsește (instalați pachetul pacman-contrib). RiceCooker nu rulează "
        "niciodată 'pacman -Sy' pentru verificare, deoarece o actualizare parțială poate strica "
        "Arch Linux.",
    "pacman is missing.": "pacman lipsește.",
    "dnf is missing.": "dnf lipsește.",
    "rpm is missing.": "rpm lipsește.",
    "dpkg is missing.": "dpkg lipsește.",
    "apt-get is missing.": "apt-get lipsește.",
    "Flatpak is not installed.": "Flatpak nu este instalat.",
    "pkexec (polkit) is missing, so administrator rights cannot be requested.":
        "pkexec (polkit) lipsește, așa că nu se pot cere drepturi de administrator.",
    "Last checked: {}": "Ultima verificare: {}",
    "Not checked yet": "Încă neverificat",
    "Working…": "Se lucrează…",
    "Working… {}%": "Se lucrează… {}%",
    "Check failed: {}": "Verificarea a eșuat: {}",
    "{} update(s) ready to install": "Actualizări gata de instalare: {}",
    "1 update available": "1 actualizare disponibilă",
    "{} updates available": "{} actualizări disponibile",
    "1 security update available": "1 actualizare de securitate disponibilă",
    "{} updates available ({} security)": "{} actualizări disponibile ({} securitate)",
    "Your software is up to date": "Software-ul dvs. este la zi",
    "Security": "Securitate",
    "Check for updates": "Caută actualizări",
    "Install all updates": "Instalează toate",
    "Installation failed: {}": "Instalarea a eșuat: {}",
    "{} updates installed.": "Actualizări instalate: {}.",
    "Restart the computer to finish.": "Reporniți computerul pentru a finaliza.",
    "Automatic checks": "Verificări automate",
    "Check for updates automatically": "Caută automat actualizări",
    "Daily": "Zilnic",
    "Weekly": "Săptămânal",
    "Update preference saved": "Preferință salvată",
    "Check automatically": "Verifică automat",
    "Notify me when updates are ready": "Anunță-mă când sunt actualizări",
    "Flatpak and other package managers are planned; today RiceCooker handles apt packages only.":
        "Flatpak și alți manageri de pachete sunt planificați; deocamdată RiceCooker gestionează "
        "doar pachete apt.",
    "{} updates are ready to install.": "Actualizări gata de instalare: {}.",
    "{} of them fix security problems.": "Dintre acestea, {} remediază probleme de securitate.",
    "Updates available": "Actualizări disponibile",
    "Uninstall": "Dezinstalează",
    "Uninstall {name}?": "Dezinstalați {name}?",
    "{name} cannot be uninstalled": "{name} nu poate fi dezinstalat",
    "{name} was uninstalled": "{name} a fost dezinstalat",
    "Uninstall failed": "Dezinstalarea a eșuat",
    "Uninstalling…": "Se dezinstalează…",
    "Waiting for authorisation…": "Se așteaptă autorizarea…",
    "Package: {package}": "Pachet: {package}",
    "Disk space freed: {size}": "Spațiu eliberat pe disc: {size}",
    "These packages will be removed too:": "Vor fi eliminate și aceste pachete:",
    "You will be asked for your password.": "Vi se va cere parola.",
    "This launcher is not part of an installed package. Only its menu entry ({path}) will be "
    "deleted.":
        "Acest lansator nu face parte dintr-un pachet instalat. Se va șterge doar intrarea din "
        "meniu ({path}).",
    "This is not an application launcher file.": "Acesta nu este un fișier lansator de aplicație.",
    "The package database could not be read.": "Baza de date a pachetelor nu a putut fi citită.",
    "The removal could not be checked.": "Eliminarea nu a putut fi verificată.",
    "The package is not installed.": "Pachetul nu este instalat.",
    "No installed package owns this launcher, so there is nothing to uninstall (Snap and AppImage "
    "applications are not handled yet).":
        "Niciun pachet instalat nu deține acest lansator, deci nu este nimic de dezinstalat "
        "(aplicațiile Snap și AppImage nu sunt încă gestionate).",
    "{package} is part of the system or of RiceBowl and cannot be uninstalled here.":
        "{package} face parte din sistem sau din RiceBowl și nu poate fi dezinstalat de aici.",
    "Removing it would also remove system packages: {list}.":
        "Eliminarea ar șterge și pachete de sistem: {list}.",
    "The Riceware release pages could not be reached.":
        "Paginile cu versiuni Riceware nu au putut fi accesate.",
    "A Riceware release is incomplete or damaged; nothing was installed.":
        "O versiune Riceware este incompletă sau deteriorată; nu s-a instalat nimic.",
    "The Riceware update failed; the previous version was restored.":
        "Actualizarea Riceware a eșuat; versiunea anterioară a fost restaurată.",
    "The Riceware update failed.":
        "Actualizarea Riceware a eșuat.",
    "No earlier Riceware version is stored for going back.":
        "Nu este salvată nicio versiune Riceware anterioară pentru revenire.",
    "Sign out and back in to use the new RiceBowl":
        "Deconectați-vă și conectați-vă din nou pentru a folosi noul RiceBowl",
    "Authorisation was refused or cancelled": "Autorizarea a fost refuzată sau anulată",
    "Another package manager is running; try again when it has finished":
        "Rulează alt manager de pachete; încercați din nou după ce termină",
    "The package servers could not be reached": "Serverele de pachete nu au putut fi contactate",
    "Icon theme": "Temă de pictograme",
    "Software Update": "Actualizare software",
    "Update history": "Istoric actualizări",
    "No updates installed yet.": "Încă nu s-au instalat actualizări.",
    "Annotate": "Adnotează",
    "Crop": "Decupează",
    "Arrow": "Săgeată",
    "Blur": "Estompează",
    "Undo": "Anulează",
    "Check for and install software updates": "Căutați și instalați actualizări software",
    "Icons": "Pictograme",
    "Rice default": "Implicit din rice",
    "Icon theme saved": "Temă salvată",
    "Desktop widgets": "Widgeturi de birou",
    "Use rice terminal style": "Stil terminal din rice",
    "Terminal style saved": "Stilul terminalului a fost salvat",
    "Colors, font and prompt of new terminals follow this rice. Your own shell files stay "
    "unchanged.":
        "Culorile, fontul și promptul terminalelor noi urmează acest rice. Fișierele dvs. shell "
        "rămân neschimbate.",
    "Show desktop widgets": "Afișează widgeturile",
    "Reset widget positions": "Resetează pozițiile widgeturilor",
    "Analog clock": "Ceas analogic",
    "Digital clock": "Ceas digital",
    "System vitals": "Starea sistemului",
    "Storage": "Stocare",
    "Network speed": "Viteză rețea",
    "Sticky note": "Notiță",
    "Focus timer": "Cronometru concentrare",
    "Note title": "Titlul notiței",
    "Save note": "Salvează notița",
    "Sticky note saved": "Notiță salvată",
    "Weather": "Vremea",
    "Date": "Data",
    "City": "Oraș",
    "Weather place": "Locul pentru meteo",
    "not set": "nestabilit",
    "Use this place": "Folosește locul",
    "Pick a place and press Use this place": "Alegeți un loc și apăsați Folosește locul",
    "No places found (or search unavailable offline)":
        "Nu s-au găsit locuri (sau căutarea nu e disponibilă offline)",
    "Weather place saved": "Loc meteo salvat",
    "Searching sends the city name to Open-Meteo.":
        "Căutarea trimite numele orașului la Open-Meteo.",
    "Drag a widget on the desktop to move it.": "Trageți un widget pe birou pentru a-l muta.",
    "Desktop widgets saved": "Widgeturile au fost salvate",
    "Widget positions reset": "Pozițiile widgeturilor au fost resetate",
    "Used by the menus, the taskbar or Dock and app shortcuts of this rice.":
        "Folosit de meniurile, bara de activități sau Dock-ul și scurtăturile de aplicații ale "
        "acestui rice.",
    "Choose a picture": "Alegeți o imagine",
    "Pictures (PNG, SVG)": "Imagini (PNG, SVG)",
    "Choose Picture…": "Alege imaginea…",
    "Restore Default": "Restabilește",
    "The rice's own icon is used.": "Se folosește pictograma proprie a rice-ului.",
    "The picture cannot be read.": "Imaginea nu poate fi citită.",
    "Choose a PNG or SVG picture": "Alegeți o imagine PNG sau SVG",
    "The picture does not exist": "Imaginea nu există",
    "Fingerprint Options…": "Opțiuni amprentă…",
    "Only if your computer has a supported fingerprint reader.":
        "Numai dacă computerul are un cititor de amprente acceptat.",
    "Your info, sign-in options": "Informațiile dvs., opțiuni de conectare",
    "Time & Language": "Oră și limbă",
    "Date, region, keyboard layout": "Dată, regiune, aranjament tastatură",
    "Update & Security": "Actualizare și securitate",
    "Teal": "Turcoaz",
    "Mint": "Mentă",
    "Rust": "Ruginiu",
    "Rose": "Trandafiriu",
    "Violet": "Violet",
    "Navy": "Bleumarin",
    "Moss": "Mușchi",
    "Steel": "Oțel",
    "Gray": "Gri",
    "No matching settings.": "Nicio setare potrivită.",
    "Choose your color": "Alegeți culoarea",
    "Custom color": "Culoare particularizată",
    "selected": "selectat",
    "Run a program or open a path": "Rulați un program sau deschideți o cale",
    "Desktop icon settings": "Setări pictograme de birou",
    "Desktop icons": "Pictograme de birou",
    "Desktop design": "Design birou",
    "In use": "În uz",
    "Next login": "Data viitoare",
    "A click switches the whole desktop at once and keeps the choice for the next login. Open "
    "programs stay open.":
        "Un clic schimbă imediat întregul birou și păstrează alegerea pentru următoarea "
        "autentificare. Programele deschise rămân deschise.",
    "No RiceBowl session is running here. The choice is used at the next login.":
        "Aici nu rulează nicio sesiune RiceBowl. Alegerea se folosește la următoarea "
        "autentificare.",
    "Shortcuts and files on the desktop": "Comenzi rapide și fișiere de pe birou",
    "Show desktop icons": "Afișează pictogramele",
    "User's Files": "Fișierele utilizatorului",
    "This PC": "Acest PC",
    "When off, shortcuts and files on the desktop are hidden.":
        "Când e dezactivat, comenzile rapide și fișierele de pe birou sunt ascunse.",
    "Show the search box": "Afișează caseta de căutare",
    "When off, the taskbar shows a search icon.":
        "Când e dezactivat, bara de activități afișează o pictogramă de căutare.",
    "Show labels on taskbar buttons": "Afișează etichete pe butoanele din bara de activități",
    "When off, open windows are shown as icons only.":
        "Când e dezactivat, ferestrele deschise apar doar ca pictograme.",
    "Right-click a taskbar button to pin an app to the taskbar or unpin it.":
        "Faceți clic dreapta pe un buton din bara de activități pentru a fixa o aplicație pe bară "
        "sau a anula fixarea.",
    "Show accent color on the following surfaces":
        "Afișează culoarea de accent pe următoarele suprafețe",
    "Title bars and window borders": "Bare de titlu și chenare de fereastră",
    "Applies at once to the taskbar, Start, flyouts and this window.":
        "Se aplică imediat barei de activități, meniului Start, panourilor flotante și acestei "
        "ferestre.",
    "Open quick settings": "Deschide setările rapide",
    "Open the terminal": "Deschide terminalul",
    "Shortcuts of this rice": "Comenzile acestui rice",
    "These shortcuts belong to the rice and cannot be changed here.":
        "Aceste comenzi țin de rice și nu pot fi modificate aici.",
    "Open Start": "Deschide meniul Start",
    "Search apps and files": "Căutare aplicații și fișiere",
    "Open the file manager": "Deschide managerul de fișiere",
    "Open Settings": "Deschide Setări",
    "Open the Action Center": "Deschide Centrul de acțiune",
    "Lock the screen": "Blochează ecranul",
    "Show the desktop": "Afișează biroul",
    "Open Task View": "Deschide Vizualizare activități",
    "Switch windows": "Comută între ferestre",
    "Switch windows backwards": "Comută ferestrele invers",
    "Snap the window left": "Fixează fereastra în stânga",
    "Snap the window right": "Fixează fereastra în dreapta",
    "Snap the window up": "Fixează fereastra sus",
    "Snap the window down": "Fixează fereastra jos",
    "Maximize window": "Maximizează fereastra",
    "Restore window": "Restaurează fereastra",
    "Previous virtual desktop": "Desktopul virtual anterior",
    "Next virtual desktop": "Desktopul virtual următor",
    "Take a screenshot": "Faceți o captură de ecran",
    "Open the emoji picker": "Deschide selectorul de emoji",
    "Locks with the Windows 10 lock screen of this rice.":
        "Blochează cu ecranul de blocare Windows 10 al acestui rice.",
    "Accent color": "Culoare de accent",
    "Display settings": "Setări ecran",
    "Personalize": "Personalizează",
    "Text Document": "Document text",
    "Switch Desktop Rice…": "Schimbă rice-ul…",
    "Choose either Luna, Meridian, or Windows 10 settings view":
        "Alegeți vizualizarea setărilor: Luna, Meridian sau Windows 10",
    "Saved layout": "Aranjament salvat",
    "Volume": "Volum",
    "Media": "Media",
    "Keyboard": "Tastatură",
    "Power Schemes": "Scheme de alimentare",
    "Advanced": "Avansat",
    "Settings for this power scheme": "Setări pentru această schemă de alimentare",
    "Running on batteries": "Pe baterie",
    "Change how the desktop looks the next time you log in":
        "Schimbați aspectul biroului de la următoarea autentificare",
    "Connect to Wi-Fi and manage saved networks":
        "Conectați-vă la Wi-Fi și gestionați rețelele salvate",
    "Change the volume and choose speakers or a microphone":
        "Schimbați volumul și alegeți difuzoarele sau un microfon",
    "Change the screen resolution and size of items; a trial undoes itself unless you keep it":
        "Schimbați rezoluția ecranului și mărimea elementelor; un test se anulează singur dacă nu "
        "îl păstrați",
    "Connect headsets, phones and other wireless devices":
        "Conectați căști, telefoane și alte dispozitive fără fir",
    "Choose when the screen turns off and when the computer stands by":
        "Alegeți când se stinge ecranul și când intră computerul în standby",
    "Set the time zone and keep the clock correct":
        "Stabiliți fusul orar și mențineți ceasul exact",
    "Make the computer easier to see and use": "Faceți computerul mai ușor de văzut și de folosit",
    "Choose how messages from programs are shown":
        "Alegeți cum sunt afișate mesajele de la programe",
    "Change the clock, the taskbar and the notification area":
        "Modificați ceasul, bara de activități și zona de notificare",
    "Change the language and the keyboard layout": "Schimbați limba și aranjamentul tastaturii",
    "Change your password": "Schimbați-vă parola",
    "See which updates are ready to install": "Vedeți ce actualizări sunt gata de instalare",
    "See your printers and choose the default one":
        "Vedeți imprimantele și alegeți-o pe cea implicită",
    "Choose the programs that open web pages, e-mail, folders and the terminal":
        "Alegeți programele care deschid pagini web, e-mail, dosare și terminalul",
    "Learn how this desktop works and where to find each setting":
        "Aflați cum funcționează acest birou și unde găsiți fiecare setare",
    "5 minutes": "5 minute",
    "10 minutes": "10 minute",
    "15 minutes": "15 minute",
    "30 minutes": "30 de minute",
    "1 hour": "1 oră",
    "{} (custom)": "{} (particularizat)",
    "Power Saver": "Economisire energie",
    "Balanced": "Echilibrat",
    "Performance": "Performanță",
    "24-hour  ·  14:05": "24 de ore  ·  14:05",
    "12-hour  ·  2:05 PM": "12 ore  ·  2:05 PM",
    "Control Panel": "Panou de control",
    "Control Panel · RiceBowl Luna": "Panou de control · RiceBowl Luna",
    "RiceSpice · System settings": "RiceSpice · Setări de sistem",
    "RiceSpice {} settings": "Setări RiceSpice {}",
    "Choose a Control Panel task": "Alegeți o activitate din Panoul de control",
    "Pick a task below. Changes are applied after you confirm them.":
        "Alegeți o activitate de mai jos. Modificările se aplică după confirmare.",
    "Back to previous Control Panel view": "Înapoi la vizualizarea anterioară",
    "◀ Back": "◀ Înapoi",
    "Forward ▶": "Înainte ▶",
    "Forward to next Control Panel view": "Înainte la vizualizarea următoare",
    "Home": "Pornire",
    "Show all Control Panel settings": "Afișează toate setările din Panoul de control",
    "All settings": "Toate setările",
    "Find a setting…": "Căutați o setare…",
    "Search available Control Panel pages": "Căutați în paginile disponibile din Panoul de control",
    "Control Panel Tasks": "Activități Panou de control",
    "Switch to Classic View": "Comutare la vizualizarea clasică",
    "Switch to Category View": "Comutare la vizualizarea pe categorii",
    "Switch Control Panel category or classic view":
        "Comutați între categorii și vizualizarea clasică",
    "Classic View": "Vizualizare clasică",
    "Pick a category": "Alegeți o categorie",
    "Open an individual settings applet.": "Deschideți un miniprogram de setări individual.",
    "Pick a category to configure your computer.":
        "Alegeți o categorie pentru a configura computerul.",
    "Search settings": "Căutare în setări",
    "Search results": "Rezultatele căutării",
    "No matching settings. Try Network, Sound, Display or Power.":
        "Nicio setare potrivită. Încercați Rețea, Sunet, Ecran sau Alimentare.",
    "Related controls": "Vedeți și",
    "Open a settings page": "Deschideți o pagină de setări",
    "This settings page is unavailable": "Această pagină de setări nu este disponibilă",
    "Unknown Control Panel category": "Categorie necunoscută în Panoul de control",
    "Unknown RiceSpice settings page": "Pagină de setări RiceSpice necunoscută",
    "RiceSpice requires GTK3 introspection support":
        "RiceSpice necesită suport de introspecție GTK3",
    "Working with system services…": "Se lucrează cu serviciile de sistem…",
    "System request in progress; retry this action when it finishes.":
        "O solicitare de sistem este în curs; reîncercați acțiunea după ce se termină.",
    "Another system request is still finishing…": "Altă solicitare de sistem încă se încheie…",
    "System request unavailable: settings window is closing":
        "Solicitarea de sistem nu e posibilă: fereastra de setări se închide",
    "Unavailable or denied: {}": "Indisponibil sau refuzat: {}",
    "Unavailable or denied": "Indisponibil sau refuzat",
    "Unavailable": "Indisponibil",
    "Appearance & desktop": "Aspect și birou",
    "Hardware & connectivity": "Hardware și conectivitate",
    "System & accessibility": "Sistem și accesibilitate",
    "Network": "Rețea",
    "NetworkManager connectivity and Wi-Fi radio": "Conectivitate NetworkManager și radio Wi-Fi",
    "Sound": "Sunet",
    "Audio devices and media playback": "Dispozitive audio și redare media",
    "Notifications": "Notificări",
    "RicePop alerts and Do Not Disturb": "Alerte RicePop și Nu deranja",
    "Bluetooth": "Bluetooth",
    "Adapter and paired devices": "Adaptor și dispozitive asociate",
    "Displays": "Ecrane",
    "Monitors, scaling and arrangement": "Monitoare, scalare și aranjare",
    "Input": "Intrare",
    "Accessibility": "Accesibilitate",
    "Assistive preferences": "Preferințe de asistare",
    "Cursor size, text scale, high contrast and screen reader":
        "Mărimea cursorului, scalarea textului, contrast ridicat și cititor de ecran",
    "Date & time": "Data și ora",
    "System clock and timezone preferences": "Preferințe pentru ceasul sistemului și fusul orar",
    "Power & security": "Alimentare și securitate",
    "Lock and suspend via system services": "Blocare și suspendare prin serviciile de sistem",
    "Rice & appearance": "Rice și aspect",
    "Next-login shell recipe selection":
        "Alegerea rețetei de shell pentru următoarea autentificare",
    "Language & region": "Limbă și regiune",
    "System locale and keyboard layout":
        "Setările regionale ale sistemului și aranjamentul tastaturii",
    "User accounts": "Conturi de utilizator",
    "Current user and password": "Utilizatorul curent și parola",
    "Updates": "Actualizări",
    "Pending package updates": "Actualizări în așteptare",
    "Printers": "Imprimante",
    "CUPS print queues and default printer": "Cozi de imprimare CUPS și imprimanta implicită",
    "Default programs": "Programe implicite",
    "Browser, mail, file manager and terminal": "Browser, e-mail, manager de fișiere și terminal",
    "Appearance and Themes": "Aspect și teme",
    "Choose the RiceBowl appearance for next login":
        "Alegeți aspectul RiceBowl pentru următoarea autentificare",
    "Network and Internet Connections": "Conexiuni la rețea și internet",
    "Real Wi-Fi radio and saved connections": "Radio Wi-Fi real și conexiuni salvate",
    "Sounds and Audio Devices": "Sunete și dispozitive audio",
    "Real output, input and player controls": "Controale reale pentru ieșire, intrare și redare",
    "Display": "Ecran",
    "Wayland displays, scaling and safe rollback": "Ecrane Wayland, scalare și revenire sigură",
    "Pointer, touchpad, TrackPoint and keyboard repeat":
        "Indicator, touchpad, TrackPoint și repetarea tastelor",
    "Bluetooth Devices": "Dispozitive Bluetooth",
    "Real adapter and paired devices": "Adaptor real și dispozitive asociate",
    "Performance and Maintenance": "Performanță și întreținere",
    "Power profiles and session controls": "Profiluri de alimentare și controlul sesiunii",
    "Date, Time and Regional Options": "Dată, oră și opțiuni regionale",
    "Time zone and time synchronization": "Fus orar și sincronizarea orei",
    "Accessibility Options": "Opțiuni de accesibilitate",
    "Assistive preferences for next login":
        "Preferințe de asistare pentru următoarea autentificare",
    "RicePop history and banner preferences": "Istoricul RicePop și preferințele bannerelor",
    "Taskbar and Start Menu": "Bară de activități și Start",
    "XP panel actions and notification area": "Acțiunile panoului XP și zona de notificare",
    "Language and Regional Settings": "Setări regionale și de limbă",
    "User Accounts": "Conturi de utilizator",
    "Current user and password change": "Utilizatorul curent și schimbarea parolei",
    "Automatic Updates": "Actualizări automate",
    "Pending package updates and the update tool":
        "Actualizări în așteptare și instrumentul de actualizare",
    "Printers and Faxes": "Imprimante și faxuri",
    "Default browser, mail, file manager and terminal":
        "Browser, e-mail, manager de fișiere și terminal implicite",
    "Help and Support": "Ajutor și asistență",
    "How this desktop works and where each setting lives":
        "Cum funcționează acest birou și unde se află fiecare setare",
    "Desktop style, monitors and taskbar": "Stilul biroului, monitoare și bara de activități",
    "Wi-Fi, saved connections and Bluetooth": "Wi-Fi, conexiuni salvate și Bluetooth",
    "Sounds, Speech, and Audio Devices": "Sunete, vorbire și dispozitive audio",
    "Playback, recording and notifications": "Redare, înregistrare și notificări",
    "Power, date and time, language and updates": "Alimentare, dată și oră, limbă și actualizări",
    "Make the desktop easier to use": "Faceți biroul mai ușor de folosit",
    "Apply": "Aplică",
    "Apply ": "Aplică: ",
    "Cancel": "Anulează",
    "Lock or stand by now": "Blocare sau standby acum",
    "Close this page. Pending changes are applied first; settings that were applied earlier stay "
    "applied.":
        "Închide această pagină. Modificările în așteptare se aplică mai întâi; setările aplicate "
        "anterior rămân aplicate.",
    "Close this page without applying pending changes. Settings that were already applied stay "
    "applied.":
        "Închide această pagină fără a aplica modificările în așteptare. Setările deja aplicate "
        "rămân aplicate.",
    "Nothing to apply here: each setting on this page takes effect when you change it or press "
    "its own button.":
        "Nu e nimic de aplicat aici: fiecare setare de pe această pagină are efect când o "
        "modificați sau apăsați butonul ei.",
    "Nothing to apply yet: change a setting first.":
        "Încă nu e nimic de aplicat: modificați mai întâi o setare.",
    "Connect": "Conectează",
    "Password…": "Parolă…",
    "Connect ": "Conectare: ",
    "Disconnect": "Deconectează",
    "Disconnect ": "Deconectare: ",
    "Connected": "Conectat",
    "Disconnected": "Deconectat",
    "Open": "Deschide",
    "Open ": "Deschide: ",
    "Opens ": "Deschide ",
    "Browse ": "Răsfoire: ",
    "Refresh": "Reîmprospătează",
    "Check again": "Verifică din nou",
    "Never": "Niciodată",
    "{} hours": "{} ore",
    "1 minute": "1 minut",
    "{} minutes": "{} minute",
    "{} seconds": "{} secunde",
    "Off": "Oprit",
    "On": "Pornit",
    "Next": "Următorul",
    "Previous": "Anteriorul",
    "Current": "Curent",
    "Current: ": "Curent: ",
    "Current: {}, scale {}, position {},{}": "Curent: {}, scară {}, poziție {},{}",
    "Selected: ": "Selectat: ",
    "Preview: ": "Previzualizare: ",
    "Running now: ": "Rulează acum: ",
    "Next login: ": "Data viitoare: ",
    "This session: ": "Această sesiune: ",
    "Current state: ": "Starea actuală: ",
    "Groups: ": "Grupuri: ",
    "Use at next login": "Folosește la autentificare",
    "Applied to this session": "Aplicat acestei sesiuni",
    "Saved, but not applied to this session: {}": "Salvat, dar neaplicat acestei sesiuni: {}",
    "This setting is not yet implemented directly by RiceSpice.":
        "Această setare nu este încă implementată direct de RiceSpice.",
    "No compatible settings application installed":
        "Nicio aplicație de setări compatibilă instalată",
    "Open system settings…": "Deschide setările de sistem…",
    "System settings launch requested": "S-a cerut lansarea setărilor de sistem",
    "Available system editor: ": "Editor de sistem disponibil: ",
    "External editor launched": "Editor extern lansat",
    "No {} is installed.": "{} nu este instalat.",
    "Turning Wi-Fi off can disconnect an active network session.":
        "Oprirea Wi-Fi poate întrerupe o conexiune de rețea activă.",
    "Refresh visible networks": "Reîmprospătează rețelele vizibile",
    "Wi-Fi radio: enabled": "Radio Wi-Fi: activat",
    "Wi-Fi radio: disabled": "Radio Wi-Fi: dezactivat",
    "Enable Wi-Fi": "Activează Wi-Fi",
    "Disable Wi-Fi": "Dezactivează Wi-Fi",
    "Visible networks": "Rețele vizibile",
    "Enable Wi-Fi to look for networks.": "Activați Wi-Fi pentru a căuta rețele.",
    "No networks reported. Try Refresh; scanning may be unavailable.":
        "Nu a fost raportată nicio rețea. Încercați Reîmprospătează; este posibil ca scanarea să "
        "nu fie disponibilă.",
    "Switch Wi-Fi from {} to {}?": "Comutați Wi-Fi de la {} la {}?",
    "Connect to {}": "Conectare la {}",
    "Wi-Fi password": "Parolă Wi-Fi",
    "Password for {}": "Parolă pentru {}",
    "Password for ": "Parolă pentru ",
    "Enter password for {}": "Introduceți parola pentru {}",
    "Enterprise Wi-Fi and VPN enrollment": "Înrolare Wi-Fi de întreprindere și VPN",
    "Add enterprise Wi-Fi profile…": "Adaugă profil Wi-Fi de întreprindere…",
    "Saved Ethernet, Wi-Fi and VPN profiles": "Profiluri Ethernet, Wi-Fi și VPN salvate",
    "Saved Ethernet and Wi-Fi profiles": "Profiluri Ethernet și Wi-Fi salvate",
    "No VPN connection is set up. Import an OpenVPN (.ovpn) or WireGuard (.conf) file to add one.":
        "Nu este configurată nicio conexiune VPN. Importați un fișier OpenVPN (.ovpn) sau "
        "WireGuard (.conf) pentru a adăuga una.",
    "Connecting may interrupt an active network or tunnel. An imported profile is not activated "
    "automatically.":
        "Conectarea poate întrerupe o rețea sau un tunel activ. Un profil importat nu este "
        "activat automat.",
    "Network profiles unavailable: {}": "Profiluri de rețea indisponibile: {}",
    "No supported saved profiles were reported.":
        "Nu a fost raportat niciun profil salvat compatibil.",
    "Connect with 802.1X password: ": "Conectare cu parolă 802.1X: ",
    "NetworkManager editor launched": "Editorul NetworkManager a fost pornit",
    "Add enterprise Wi-Fi": "Adaugă Wi-Fi de întreprindere",
    "Save profile": "Salvează profilul",
    "Wi-Fi SSID": "SSID Wi-Fi",
    "Network username": "Utilizator de rețea",
    "Absolute path, otherwise system CAs":
        "Cale absolută, altfel autoritățile de certificare ale sistemului",
    "Authentication": "Autentificare",
    "Enterprise EAP authentication method": "Metodă de autentificare EAP (întreprindere)",
    "Choose an enterprise authentication method":
        "Alegeți o metodă de autentificare de întreprindere",
    "Enterprise Wi-Fi password": "Parolă Wi-Fi de întreprindere",
    "Enterprise network password": "Parola rețelei de întreprindere",
    "Import VPN configuration": "Importă configurație VPN",
    "Import profile": "Importă profil",
    "Refresh devices and players": "Reîmprospătează dispozitive și playere",
    "Current audio and media state": "Starea curentă audio și media",
    "Playback and recording devices": "Dispozitive de redare și înregistrare",
    "Audio devices unavailable: {}": "Dispozitive audio indisponibile: {}",
    "Output": "Ieșire",
    "Microphone": "Microfon",
    "No devices available": "Niciun dispozitiv disponibil",
    "Select an available device first": "Selectați mai întâi un dispozitiv disponibil",
    "Set default {}": "Setează implicit {}",
    "Master volume": "Volum general",
    "Volume unavailable: {}": "Volum indisponibil: {}",
    "Output volume": "Volum de ieșire",
    "Microphone volume": "Volum microfon",
    "Mute ": "Fără sunet: ",
    "Unmute ": "Cu sunet: ",
    "Volume and output per application": "Volum și ieșire pentru fiecare aplicație",
    "Application playback controls unavailable: {}":
        "Controalele de redare pentru aplicații sunt indisponibile: {}",
    "No active playback streams. Start audio in an application and refresh this page.":
        "Nu există fluxuri de redare active. Porniți sunetul într-o aplicație și reîmprospătați "
        "această pagină.",
    "This stream has no verifiable audio client. Controls are unavailable; refresh after "
    "reconnecting.":
        "Acest flux nu are un client audio verificabil. Controalele sunt indisponibile; "
        "reîmprospătați după reconectare.",
    "Choose an output device for ": "Alegeți un dispozitiv de ieșire pentru ",
    "Move ": "Mută: ",
    "Set ": "Setează: ",
    "Now playing": "În redare",
    "Media session unavailable: ": "Sesiune media indisponibilă: ",
    "No MPRIS-compatible media player is running.":
        "Nu rulează niciun player media compatibil MPRIS.",
    "Pause": "Pauză",
    "Play": "Redare",
    "Playing": "Se redă",
    "PlayPause": "Redare/Pauză",
    "Refresh Bluetooth devices": "Reîmprospătează dispozitivele Bluetooth",
    "Bluetooth adapter: on": "Adaptor Bluetooth: pornit",
    "Bluetooth adapter: off": "Adaptor Bluetooth: oprit",
    "Turn Bluetooth off": "Oprește Bluetooth",
    "Turn Bluetooth on": "Pornește Bluetooth",
    "Known devices": "Dispozitive cunoscute",
    "No known devices. Pairing is handled by a Bluetooth agent.":
        "Niciun dispozitiv cunoscut. Asocierea este gestionată de un agent Bluetooth.",
    "When the computer is idle": "Când computerul este inactiv",
    "Lock the computer after": "Blochează computerul după",
    "Plugged in": "La priză",
    "On battery": "Pe baterie",
    "Plugged in: ": "La priză: ",
    "On battery: ": "Pe baterie: ",
    "Turn off the screen after": "Oprește ecranul după",
    "Stand by after": "Suspendare după",
    "Stand by": "Suspendare",
    "When the lid is closed": "La închiderea capacului",
    "When the lid or power button is used": "La folosirea capacului sau butonului de pornire",
    "When the power button is pressed": "La apăsarea butonului de pornire",
    "Ask what to do": "Întreabă ce să fac",
    "Do nothing": "Nu face nimic",
    "Applies from the next RiceBowl login. Timeouts for plugged in or on battery are chosen by "
    "the power source when you log in. Locking is also done before every stand by.":
        "Se aplică de la următoarea autentificare în RiceBowl. Timpii pentru alimentare la priză "
        "sau pe baterie sunt aleși în funcție de sursa de alimentare la autentificare. Înainte de "
        "fiecare suspendare se face și blocarea.",
    "Save power options for next login": "Salvează opțiunile pentru următoarea autentificare",
    "Unavailable: wlopm (screen power control) is not installed, so the screen is never turned "
    "off.":
        "Indisponibil: wlopm (controlul alimentării ecranului) nu este instalat, așa că ecranul "
        "nu este oprit niciodată.",
    "The saved energy settings are damaged and were ignored. Save them again in the settings "
    "under Power.":
        "Setările de energie salvate sunt deteriorate și au fost ignorate. Salvați-le din nou în "
        "setări, la Alimentare.",
    "Energy profile": "Profil de energie",
    "Apply energy profile": "Aplică profilul de energie",
    "Select a power profile first": "Selectați mai întâi un profil de energie",
    "No supported power-profile service or active profile available.":
        "Nu este disponibil niciun serviciu de profiluri de energie compatibil sau profil activ.",
    "Refresh power state": "Reîmprospătează starea energiei",
    "Battery: ": "Baterie: ",
    "Battery": "Baterie",
    "No battery detected": "Nicio baterie detectată",
    "Lock screen": "Blocare ecran",
    "Lock screen launched": "Blocarea ecranului a fost pornită",
    "Lock the current desktop or request a system suspend.":
        "Blocați desktopul curent sau solicitați suspendarea sistemului.",
    "Suspend computer…": "Suspendare computer…",
    "Suspend this computer now?": "Suspendați acum acest computer?",
    "Suspend requested": "Suspendare solicitată",
    "Suspend is disabled in nested preview": "Suspendarea este dezactivată în previzualizare",
    "Language and locale": "Limbă și setări regionale",
    "System locale: ": "Setări regionale: ",
    "The locale is shown from systemd-localed. Changing the interface language needs installed "
    "language packs and is not done here.":
        "Setările regionale sunt preluate din systemd-localed. Schimbarea limbii interfeței "
        "necesită pachete de limbă instalate și nu se face aici.",
    "Keyboard layout": "Aranjament tastatură",
    "Game controller": "Controler de joc",
    "Controller": "Controler",
    "Use a game controller as mouse and keyboard":
        "Folosește un controler de joc ca mouse și tastatură",
    "This needs riceplate-native, which is not installed.":
        "Pentru aceasta este nevoie de riceplate-native, care nu este instalat.",
    "Connected: {}": "Conectat: {}",
    "No permission to read {}": "Fără permisiune de a citi {}",
    "No game controller is connected.": "Niciun controler de joc conectat.",
    "Left stick: pointer. Right stick: scroll. Bottom button (A): click and drag. Left button (X): right click. Top button (Y): Enter. Right button (B): Escape.":
        "Maneta stângă: cursor. Maneta dreaptă: derulare. Butonul de jos (A): clic și tragere. Butonul din stânga (X): clic dreapta. Butonul de sus (Y): Enter. Butonul din dreapta (B): Escape.",
    "D-pad: arrow keys. Shoulder buttons: previous and next field. Start: start menu. Select: last window. Triggers: slower and faster pointer.":
        "D-pad: taste săgeți. Butoanele de sus: câmpul anterior și următor. Start: meniul Start. Select: ultima fereastră. Declanșatoare: cursor mai lent și mai rapid.",
    "While a game, Steam or a browser uses the controller, it does not move the desktop.":
        "Cât timp un joc, Steam sau un browser folosește controlerul, acesta nu comandă desktopul.",
    "Game controller switched on": "Controlerul de joc a fost activat",
    "Game controller switched off": "Controlerul de joc a fost dezactivat",
    "Mirror screens": "Oglindirea ecranelor",
    "{} repeats the picture of {}. Size and position are chosen automatically; end the mirroring to change them yourself.":
        "{} repetă imaginea de pe {}. Dimensiunea și poziția sunt alese automat; oprește oglindirea pentru a le schimba.",
    "Stop mirroring": "Oprește oglindirea",
    "Turn on a second monitor first.": "Pornește mai întâi un al doilea monitor.",
    "Every monitor shows what {} shows, for example on a projector. Black bars appear where the shapes differ.":
        "Fiecare monitor arată ce arată {}, de exemplu pe un proiector. Apar benzi negre acolo unde formatul diferă.",
    "Show the same picture on all monitors": "Arată aceeași imagine pe toate monitoarele",
    "The monitors are too different to show the same picture":
        "Monitoarele sunt prea diferite pentru a arăta aceeași imagine",
    "Mirroring needs two monitors": "Oglindirea are nevoie de două monitoare",
    "Mirroring could not be verified": "Oglindirea nu a putut fi verificată",
    "Firewall": "Firewall",
    "No firewall is installed. Install the package ufw to use this switch.":
        "Nu este instalat niciun firewall. Instalează pachetul ufw pentru a folosi acest comutator.",
    "No firewall is installed": "Nu este instalat niciun firewall",
    "Turn on the firewall?": "Pornești firewall-ul?",
    "Remote access by SSH is running on this computer. The firewall may block it unless a rule allows it.":
        "Pe acest calculator rulează accesul la distanță prin SSH. Firewall-ul îl poate bloca dacă nicio regulă nu îl permite.",
    "Turn off the firewall?": "Oprești firewall-ul?",
    "Other devices in the network can then reach every open service of this computer.":
        "Alte dispozitive din rețea pot ajunge atunci la orice serviciu deschis al acestui calculator.",
    "Block unasked connections from outside": "Blochează conexiunile nesolicitate din exterior",
    "Use the firewall": "Folosește firewall-ul",
    "Firewall switched on": "Firewall pornit",
    "Firewall switched off": "Firewall oprit",
    "The firewall's own rules let connections from outside in by default.":
        "Regulile proprii ale firewall-ului permit implicit conexiunile din exterior.",
    "Uses {} with its existing rules and stays after a restart. Surfing, mail and games keep working; sharing files or a printer from this computer may need a rule.":
        "Folosește {} cu regulile existente și rămâne activ după repornire. Navigarea, e-mailul și jocurile funcționează în continuare; partajarea de fișiere sau a unei imprimante de pe acest calculator poate necesita o regulă.",
    "The firewall did not change its state": "Firewall-ul nu și-a schimbat starea",
    "Touchpad gestures": "Gesturi pe touchpad",
    "Control the desktop with three fingers": "Controlează desktopul cu trei degete",
    "Touchpad gestures switched on": "Gesturile pe touchpad au fost activate",
    "Touchpad gestures switched off": "Gesturile pe touchpad au fost dezactivate",
    "Restart the computer once after installing RiceBowl.":
        "Repornește calculatorul o dată după instalarea RiceBowl.",
    "No touchpad that recognises three fingers was found.":
        "Nu a fost găsit niciun touchpad care recunoaște trei degete.",
    "Swipe down: show the desktop. Swipe up: bring the windows back.":
        "Glisează în jos: arată desktopul. Glisează în sus: readu ferestrele.",
    "Swipe up: all windows. Swipe down: show the desktop. Swipe left or right: next or previous desktop.":
        "Glisează în sus: toate ferestrele. În jos: arată desktopul. La stânga sau la dreapta: desktopul următor sau anterior.",
    "Game mode": "Mod joc",
    "Full power and no notifications while playing": "Putere maximă și fără notificări în timpul jocului",
    "Game mode switched on": "Modul joc a fost activat",
    "Game mode switched off": "Modul joc a fost dezactivat",
    "Uses the performance profile and Do Not Disturb. Switching it off brings back what was set before.":
        "Folosește profilul de performanță și „Nu deranja”. La dezactivare revine ce era setat înainte.",
    "This computer has no performance profile.": "Acest calculator nu are un profil de performanță.",
    "Firmware": "Firmware",
    "Updates from the makers for the BIOS and connected devices. Each one is installed on its own, never with the other updates.":
        "Actualizări de la producători pentru BIOS și dispozitivele conectate. Fiecare se instalează separat, niciodată împreună cu celelalte.",
    "Check for firmware updates": "Caută actualizări de firmware",
    "No firmware updates found.": "Nu s-au găsit actualizări de firmware.",
    "Install firmware for {}?": "Instalezi firmware pentru {}?",
    "Keep the charger connected and do not switch the computer or the device off until it is finished. A firmware update cannot be undone here.":
        "Ține încărcătorul conectat și nu opri calculatorul sau dispozitivul până la final. O actualizare de firmware nu poate fi anulată aici.",
    "Shut the computer down to finish.": "Oprește calculatorul pentru a finaliza.",
    "Firmware prepared": "Firmware pregătit",
    "Firmware installed": "Firmware instalat",
    "Connect the charger first.": "Conectează mai întâi încărcătorul.",
    "Charge the battery first.": "Încarcă mai întâi bateria.",
    "Charge the device first.": "Încarcă mai întâi dispozitivul.",
    "Open the lid first.": "Deschide mai întâi capacul.",
    "Connect a screen first.": "Conectează mai întâi un ecran.",
    "The device cannot be reached. Connect it or switch it on.":
        "Dispozitivul nu este accesibil. Conectează-l sau pornește-l.",
    "Already prepared. Restart the computer to finish.":
        "Deja pregătit. Repornește calculatorul pentru a finaliza.",
    "An update is already running.": "O actualizare rulează deja.",
    "This device cannot be updated right now.": "Acest dispozitiv nu poate fi actualizat acum.",
    "The offered firmware has changed. Check again.": "Firmware-ul oferit s-a schimbat. Verifică din nou.",
    "fwupd gave an answer that RiceBowl does not understand":
        "fwupd a dat un răspuns pe care RiceBowl nu îl înțelege",
    "Startup apps": "Aplicații la pornire",
    "Wallpaper per screen": "Imagine de fundal pe ecran",
    "Refresh Focus assist state": "Reîmprospătează starea asistentului de concentrare",
    "Night light unavailable": "Lumina de noapte nu este disponibilă",
    "Night light schedule": "Programul luminii de noapte",
    "Device specifications": "Specificațiile dispozitivului",
    "Back": "Înapoi",
    "Your computer is up to date": "Computerul este la zi",
    "Shell menus, the Dock, Launchpad, RiceBowl window fades and GTK app animations change at once instead of animating. Third-party window movement remains owned by the compositor.":
        "Meniurile, Dock-ul, Launchpad-ul, estomparea ferestrelor RiceBowl și animațiile aplicațiilor GTK se schimbă imediat, fără animație. Mișcarea ferestrelor altor programe rămâne controlată de compozitor.",
    "Touch and rotation": "Atingere și rotire",
    "Touch: tap clicks, holding for half a second right-clicks.":
        "Atingere: o atingere face clic, menținerea jumătate de secundă face clic dreapta.",
    "Rotate the screen automatically": "Rotește automat ecranul",
    "Off by default. Uses the built-in display only.":
        "Dezactivat implicit. Folosește doar ecranul încorporat.",
    "Apply rotation setting": "Aplică setarea de rotire",
    "Open on-screen keyboard": "Deschide tastatura virtuală",
    "On-screen keyboard started: {}": "Tastatură virtuală pornită: {}",
    "No on-screen keyboard is installed (wvkbd, squeekboard or onboard).":
        "Nu este instalată nicio tastatură virtuală (wvkbd, squeekboard sau onboard).",
    "Auto-rotate needs iio-sensor-proxy (monitor-sensor), which is not installed":
        "Rotirea automată necesită iio-sensor-proxy (monitor-sensor), care nu este instalat",
    "Auto-rotate needs wlr-randr, which is not installed":
        "Rotirea automată necesită wlr-randr, care nu este instalat",
    "The iio-sensor-proxy service does not answer": "Serviciul iio-sensor-proxy nu răspunde",
    "No accelerometer was found": "Nu a fost găsit niciun accelerometru",
    "No on-screen keyboard is installed": "Nu este instalată nicio tastatură virtuală",
    "The on-screen keyboard could not be started": "Tastatura virtuală nu a putut fi pornită",
    "Cannot open touch preferences": "Preferințele de atingere nu pot fi deschise",
    "Unsafe touch preferences file": "Fișier de preferințe pentru atingere nesigur",
    "Unsafe touch preference directory": "Director de preferințe pentru atingere nesigur",
    "Invalid touch preferences": "Preferințe de atingere nevalide",
    "Keyboard layout for this session": "Aranjamentul tastaturii pentru această sesiune",
    "Switch layout for this session": "Comută aranjamentul pentru această sesiune",
    "Keyboard layout of this session set to {}":
        "Aranjamentul tastaturii din această sesiune a fost setat la {}",
    "System-wide keyboard layout (all sessions)":
        "Aranjament de tastatură pentru tot sistemul (toate sesiunile)",
    "Apply as system-wide layout": "Aplică pentru tot sistemul",
    "Optional. Changes the layout for every session and login, including XFCE, and needs "
    "administrator authorization. The running session keeps its layout until you log in again.":
        "Opțional. Schimbă aranjamentul pentru toate sesiunile și autentificările, inclusiv XFCE, "
        "și necesită autorizare de administrator. Sesiunea curentă își păstrează aranjamentul "
        "până la următoarea autentificare.",
    "Applies now and ends with this session; nothing else is changed. The taskbar indicator shows "
    "the active layout.":
        "Se aplică acum și se încheie odată cu această sesiune; nimic altceva nu se schimbă. "
        "Indicatorul din bara de activități arată aranjamentul activ.",
    "Switch key: Ctrl+Alt+K cycles {}": "Tastă de comutare: Ctrl+Alt+K alternează între {}",
    "Not inside a running RiceBowl session": "Nu vă aflați într-o sesiune RiceBowl activă",
    "This session has no switchable keyboard layout":
        "Această sesiune nu are un aranjament de tastatură comutabil",
    "Open the Control Panel inside the RiceBowl labwc session to switch the layout without "
    "logging out.":
        "Deschideți Panoul de control în sesiunea RiceBowl labwc pentru a comuta aranjamentul "
        "fără deconectare.",
    "Apply keyboard layout": "Aplică aranjamentul",
    "Select a keyboard layout first": "Selectați mai întâi un aranjament de tastatură",
    "No layout list is available from this system.":
        "Acest sistem nu oferă o listă de aranjamente.",
    "Keyboard layout set to {}; applies at next login":
        "Aranjamentul tastaturii setat la {}; se aplică la următoarea autentificare",
    "Changing this affects the whole system and may require polkit authorization.":
        "Această modificare afectează întregul sistem și poate necesita autorizare polkit.",
    "User ID {} · home {} · shell {}": "ID utilizator {} · dosar personal {} · shell {}",
    "Change my password…": "Schimbă parola mea…",
    "Password change unavailable: no terminal with passwd is installed. Run passwd in a terminal.":
        "Schimbarea parolei nu este disponibilă: nu este instalat niciun terminal cu passwd. "
        "Rulați passwd într-un terminal.",
    "Password prompt opened in {}": "Solicitarea parolei s-a deschis în {}",
    "Pending updates come from the package lists already on this computer; nothing is downloaded "
    "or installed here.":
        "Actualizările în așteptare provin din listele de pachete deja existente pe acest "
        "computer; aici nu se descarcă și nu se instalează nimic.",
    "No pending updates in the current package lists":
        "Nicio actualizare în așteptare în listele de pachete curente",
    "No update tool is installed; run apt in a terminal to install updates.":
        "Nu este instalat niciun instrument de actualizare; rulați apt într-un terminal pentru a "
        "instala actualizările.",
    "Installed printers": "Imprimante instalate",
    "No printers are installed.": "Nu este instalată nicio imprimantă.",
    "Default printer": "Imprimantă implicită",
    "Set as default printer": "Setează ca implicită",
    "Select a printer first": "Selectați mai întâi o imprimantă",
    "Refresh printers": "Reîmprospătează imprimantele",
    "Add or change printers…": "Adaugă sau modifică imprimante…",
    "Adding a printer needs system-config-printer, which is not installed.":
        "Adăugarea unei imprimante necesită system-config-printer, care nu este instalat.",
    "Select a program first": "Selectați mai întâi un program",
    "Web browser": "Browser web",
    "E-mail": "E-mail",
    "E-Mail": "E-mail",
    "File manager": "Manager de fișiere",
    "Terminal": "Terminal",
    "Default Applications": "Aplicații implicite",
    "The {} default changed; refresh and retry":
        "Aplicația implicită pentru {} s-a schimbat; reîmprospătați și încercați din nou",
    "Unknown default-program role": "Rol de program implicit necunoscut",
    "This is the help that ships with RiceBowl. It is read from this computer; no online account "
    "or service is needed.":
        "Acesta este ajutorul livrat cu RiceBowl. Este citit de pe acest computer; nu este nevoie "
        "de niciun cont sau serviciu online.",
    "Start menu": "Meniul Start",
    "Programs: All Programs lists the installed applications, grouped by category.":
        "Programe: „Toate programele” listează aplicațiile instalate, grupate pe categorii.",
    "Documents: My Documents, My Recent Documents (from your recently-used list), My Pictures and "
    "My Music open real folders; a missing folder is greyed out.":
        "Documente: „Documentele mele”, „Documentele mele recente” (din lista celor folosite "
        "recent), „Imaginile mele” și „Muzica mea” deschid dosare reale; un dosar lipsă apare "
        "estompat.",
    "Settings: Control Panel, Network Connections, Printers and Faxes (only with a print service) "
    "and Taskbar and Start Menu.":
        "Setări: Panou de control, Conexiuni de rețea, Imprimante și faxuri (doar cu un serviciu "
        "de imprimare) și Bara de activități și meniul Start.",
    "Search covers programs, menu actions and recent documents. It does not index file contents "
    "or the whole disk.":
        "Căutarea acoperă programele, acțiunile din meniu și documentele recente. Nu indexează "
        "conținutul fișierelor sau întregul disc.",
    "Run starts a typed command without a shell. Log Off and Turn Off Computer (Stand By, "
    "Restart, Turn Off) ask first and use the system's own permissions; an option that is not "
    "allowed here is shown as unavailable.":
        "„Executare” pornește o comandă tastată fără shell. „Deconectare” și „Oprire computer” "
        "(Suspendare, Repornire, Oprire) cer mai întâi confirmarea și folosesc permisiunile "
        "sistemului; o opțiune nepermisă aici este afișată ca indisponibilă.",
    "Time zone and clock are on the Date and Time page.":
        "Fusul orar și ceasul se află pe pagina „Data și ora”.",
    "The native XP taskbar shows your running windows, application tray and live system "
    "indicators.":
        "Bara de activități XP nativă afișează ferestrele deschise, zona de notificare și "
        "indicatorii de sistem în timp real.",
    "Taskbar behavior": "Comportament bară",
    "Automatically hide the taskbar": "Ascunde automat bara de activități",
    "Show Quick Launch buttons": "Arată butoanele Lansare rapidă",
    "Apply taskbar options": "Aplică opțiunile barei",
    "Save taskbar options for next Luna login":
        "Salvează opțiunile barei pentru următoarea autentificare Luna",
    "Retry taskbar preferences": "Reîncearcă preferințele barei",
    "Taskbar preferences unavailable: {}":
        "Preferințele barei de activități sunt indisponibile: {}",
    "Quick Launch exposes Apps, Terminal and Show Desktop. Auto-hide reduces the panel to a "
    "3-pixel edge handle; enter the edge to reveal it. ":
        "Lansare rapidă oferă Aplicații, Terminal și „Afișează desktopul”. Ascunderea automată "
        "reduce panoul la o margine de 3 pixeli; duceți cursorul la margine pentru a-l afișa. ",
    "Both change in the running taskbar as soon as you apply them, without changing other rices.":
        "Ambele se schimbă în bara de activități curentă imediat ce le aplicați, fără a modifica "
        "alte rice-uri.",
    "Both apply at the next Luna session, without changing other rices.":
        "Ambele se aplică de la următoarea sesiune Luna, fără a modifica alte rice-uri.",
    "Taskbar position is specified by the selected Rice recipe; drag-to-reposition and a separate "
    "Lock taskbar switch are not supported.":
        "Poziția barei de activități este stabilită de rețeta Rice selectată; mutarea prin "
        "tragere și un comutator separat „Blochează bara de activități” nu sunt acceptate.",
    "Start favorites and recent programs are managed in the Start menu. Per-app icon visibility "
    "is provider-owned; no false toggles are shown.":
        "Favoritele și programele recente se gestionează din meniul Start. Vizibilitatea "
        "pictogramelor din zona de notificare depinde de fiecare aplicație; nu sunt afișate "
        "comutatoare false.",
    "Luna clock format": "Format ceas Luna",
    "Clock": "Ceas",
    "Choose the time format shown in the native Luna taskbar. ":
        "Alegeți formatul orei afișat în bara de activități Luna nativă. ",
    "It changes in the running taskbar as soon as you apply it; other rices are not changed.":
        "Se schimbă în bara de activități curentă imediat ce îl aplicați; alte rice-uri nu sunt "
        "modificate.",
    "This applies when Luna is next started; the current desktop and other rices are not changed.":
        "Se aplică la următoarea pornire a Luna; desktopul curent și alte rice-uri nu sunt "
        "modificate.",
    "Apply clock format": "Aplică formatul orei",
    "Save clock format for next Luna login":
        "Salvează formatul orei pentru următoarea autentificare Luna",
    "Choose a valid clock format": "Alegeți un format de oră valid",
    "Current saved clock format: {}": "Format de oră salvat în prezent: {}",
    "Clock preferences unavailable: {}": "Preferințele ceasului sunt indisponibile: {}",
    "Retry clock preferences": "Reîncearcă preferințele ceasului",
    "System timezone: ": "Fus orar al sistemului: ",
    "System timezone is already ": "Fusul orar al sistemului este deja ",
    "Search for a timezone": "Căutați un fus orar",
    "Search system timezones": "Caută fusuri orare",
    "Type to find a timezone; current selection is unchanged.":
        "Tastați pentru a găsi un fus orar; selecția curentă rămâne neschimbată.",
    "No matching system timezones.": "Niciun fus orar al sistemului nu corespunde.",
    "More matches exist; refine the search.": "Există mai multe rezultate; restrângeți căutarea.",
    "Apply system timezone": "Aplică fusul orar",
    "Refresh timezone": "Reîmprospătează fusul orar",
    "Changes to the system timezone require authorization from the OS.":
        "Modificarea fusului orar al sistemului necesită autorizare din partea sistemului de "
        "operare.",
    "Automatic clock synchronization": "Sincronizare automată a ceasului",
    "Enable automatic time": "Activează ora automată",
    "Disable automatic time": "Dezactivează ora automată",
    "Disable system-wide automatic time synchronization?":
        "Dezactivați sincronizarea automată a orei pentru întregul sistem?",
    "System time synchronization state is unavailable.":
        "Starea sincronizării orei sistemului nu este disponibilă.",
    "This system does not offer an automatic time service.":
        "Acest sistem nu oferă un serviciu de oră automată.",
    "Local system date and time": "Data și ora locale ale sistemului",
    "Set local system date and time": "Setează data și ora locale",
    "Only when automatic time is disabled. This changes the whole computer clock and can affect "
    "TLS, logs and running services.":
        "Doar când ora automată este dezactivată. Aceasta schimbă ceasul întregului computer și "
        "poate afecta TLS, jurnalele și serviciile în execuție.",
    "Set the entire computer's local clock to {}?":
        "Setați ceasul local al întregului computer la {}?",
    "System clock set and verified: {}": "Ceasul sistemului a fost setat și verificat: {}",
    "Open alternate system date settings…": "Deschide alte setări de dată ale sistemului…",
    "Rice recipe for the next Wayland login": "Rețeta Rice pentru următoarea autentificare Wayland",
    "Rice selection unavailable: {}": "Selecția rice este indisponibilă: {}",
    "Restore previous next-login rice":
        "Restaurează rice-ul anterior pentru următoarea autentificare",
    "Changes here apply at the next RiceBowl Wayland login, not immediately. The running desktop "
    "is shown separately.":
        "Modificările de aici se aplică la următoarea autentificare RiceBowl Wayland, nu imediat. "
        "Desktopul curent este afișat separat.",
    "Desktop theme": "Temă desktop",
    "Desktop background": "Fundal desktop",
    "Open Rice Creator for wallpaper and themes…":
        "Deschide Rice Creator pentru fundaluri și teme…",
    "Rice Creator launch requested": "S-a solicitat pornirea Rice Creator",
    "Rice Creator is not installed. Wallpaper editing is unavailable in this session.":
        "Rice Creator nu este instalat. Editarea fundalului nu este disponibilă în această "
        "sesiune.",
    "Wallpapers belong to Rice recipes. The installed Rice Creator can select bundled backgrounds "
    "or import verified private PNGs. Save and activate that recipe to use its wallpaper; this "
    "Control Panel does not silently overwrite the running desktop.":
        "Fundalurile aparțin rețetelor Rice. Rice Creator instalat poate selecta fundaluri "
        "incluse sau poate importa PNG-uri private verificate. Salvați și activați rețeta pentru "
        "a-i folosi fundalul; acest Panou de control nu suprascrie pe ascuns desktopul curent.",
    "These preferences affect only the next RiceBowl Wayland login. Other desktop sessions are "
    "not modified.":
        "Aceste preferințe afectează doar următoarea autentificare RiceBowl Wayland. Alte sesiuni "
        "desktop nu sunt modificate.",
    "Input changes apply to this RiceBowl session as soon as you press Apply and are kept for "
    "future logins. Other desktop sessions are not modified.":
        "Modificările de intrare se aplică în această sesiune RiceBowl imediat ce apăsați Aplică "
        "și se păstrează pentru autentificările viitoare. Alte sesiuni desktop nu sunt modificate.",
    "Pointer settings depend on connected device support (touchpad: {}). Keyboard repeat uses "
    "labwc's compositor settings.":
        "Setările indicatorului depind de dispozitivele conectate (touchpad: {}). Repetarea "
        "tastelor folosește setările compozitorului labwc.",
    "Private RiceSpice preferences unavailable: {}":
        "Preferințele private RiceSpice sunt indisponibile: {}",
    "Currently using inherited settings": "Se folosesc în prezent setările moștenite",
    "RiceBowl overrides enabled": "Setările RiceBowl sunt active",
    "Restore inherited settings": "Restaurează setările moștenite",
    "Restore inherited settings for next login":
        "Restaurează setările moștenite pentru următoarea autentificare",
    "Save for next RiceBowl login": "Salvează pentru următoarea autentificare RiceBowl",
    "Choose a supported value for each option":
        "Alegeți o valoare acceptată pentru fiecare opțiune",
    "Mouse pointer speed": "Viteza indicatorului mouse-ului",
    "Touchpad pointer speed": "Viteza indicatorului touchpadului",
    "TrackPoint pointer speed": "Viteza indicatorului TrackPoint",
    "No TrackPoint is connected right now; this speed cannot be applied.":
        "Niciun TrackPoint nu este conectat acum; această viteză nu poate fi aplicată.",
    "Touchpad tap to click": "Atingere pentru clic pe touchpad",
    "Disable touchpad while typing": "Dezactivează touchpadul în timp ce tastez",
    "Keyboard repeat delay (ms)": "Întârzierea repetării tastelor (ms)",
    "Keyboard repeats per second": "Repetări de taste pe secundă",
    "Cursor size (theme dependent)": "Dimensiunea cursorului (depinde de temă)",
    "Request high-contrast GTK theme": "Solicită tema GTK cu contrast ridicat",
    "Start Orca on full RiceBowl login": "Pornește Orca la autentificarea completă RiceBowl",
    "Orca is ": "Orca este ",
    "Restore RicePop appearance defaults": "Restaurează aspectul implicit RicePop",
    "Active monitors only. A trial resolution or scale is automatically reverted after 18 seconds "
    "unless you confirm it. Changes apply only to the current RiceBowl session.":
        "Doar monitoarele active. O rezoluție sau scalare de probă este anulată automat după 18 "
        "secunde dacă nu o confirmați. Modificările se aplică doar sesiunii RiceBowl curente.",
    "Refresh monitors": "Reîmprospătează monitoarele",
    "Open RiceSpice inside the opt-in RiceBowl labwc session to inspect or edit monitors.":
        "Deschideți RiceSpice în sesiunea opțională RiceBowl labwc pentru a vedea sau edita "
        "monitoarele.",
    "Open external display editor…": "Deschide editorul extern de afișare…",
    "Choose a supported mode and scale": "Alegeți un mod și o scalare acceptate",
    "Try settings on ": "Testează setările pe ",
    "Keep current ({}×)": "Păstrează ({}×)",
    "Keep current ({})": "Păstrează ({})",
    "Effective resolution and display scale": "Rezoluție efectivă și scalarea ecranului",
    "Hardware mode and refresh rate": "Mod hardware și rată de reîmprospătare",
    "This panel advertises one native hardware mode. Choose the effective desktop resolution via "
    "scaling above for sharp text.":
        "Acest ecran anunță un singur mod hardware nativ. Pentru text clar, alegeți rezoluția "
        "efectivă a desktopului prin scalarea de mai sus.",
    "Orientation": "Orientare",
    "Landscape (0°)": "Peisaj (0°)",
    "Rotated 90°": "Rotit la 90°",
    "Rotated 180°": "Rotit la 180°",
    "Rotated 270°": "Rotit la 270°",
    "Arrange side by side": "Aranjează alăturat",
    "Arrange stacked": "Aranjează suprapus",
    "Monitors in use": "Monitoare folosite",
    "One monitor always stays on. A change is undone after 18 seconds unless you confirm it.":
        "Un monitor rămâne întotdeauna pornit. O modificare este anulată după 18 secunde dacă nu "
        "o confirmați.",
    "Turn off": "Oprește",
    "Turn on": "Pornește",
    "Use only this one": "Folosește doar acesta",
    "Main monitor": "Monitor principal",
    "The taskbar menu, the desktop icons and new notifications appear there while it is connected.":
        "Meniul barei de activități, pictogramele de pe desktop și notificările noi apar acolo "
        "cât timp este conectat.",
    "Decide automatically": "Decide automat",
    "{} (not connected)": "{} (neconectat)",
    "Main monitor changed": "Monitor principal schimbat",
    "{} more entries belong to other desktops or are already part of RiceBowl; they do not start "
    "here.":
        "Încă {} intrări aparțin altor desktopuri sau fac deja parte din RiceBowl; nu pornesc "
        "aici.",
    "Startup programs unavailable: {}": "Programele de la pornire sunt indisponibile: {}",
    "{} duplicates a RiceBowl session service": "{} dublează un serviciu al sesiunii RiceBowl",
    "{} only works on X11": "{} funcționează doar pe X11",
    "not an application": "nu este o aplicație",
    "OnlyShowIn excludes this desktop": "OnlyShowIn exclude acest desktop",
    "NotShowIn excludes this desktop": "NotShowIn exclude acest desktop",
    "no Exec": "fără Exec",
    "unparsable Exec": "Exec ilizibil",
    "TryExec not found": "TryExec negăsit",
    "needs a terminal (Terminal=true)": "necesită un terminal (Terminal=true)",
    "Programs that start at login": "Programe care pornesc la autentificare",
    "Startup": "Pornire",
    "Startup program saved": "Program de pornire salvat",
    "Startup program name": "Numele programului de pornire",
    "Startup program command": "Comanda programului de pornire",
    "Nothing starts automatically when you log in.": "Nimic nu pornește automat la autentificare.",
    "Will not start": "Nu va porni",
    "Pair {}": "Asociază {}",
    "Yes": "Da",
    "Pair": "Asociază",
    "Allow": "Permite",
    "PIN or code": "PIN sau cod",
    "Enter the PIN of the device. It is often on the device or in its manual.":
        "Introduceți codul PIN al dispozitivului. Îl găsiți adesea pe dispozitiv sau în manual.",
    "Enter the number that the device shows.": "Introduceți numărul afișat de dispozitiv.",
    "Does the device show the same number?": "Dispozitivul afișează același număr?",
    "The device wants to pair with this computer. Allow it?":
        "Dispozitivul dorește să se asocieze cu acest computer. Permiteți?",
    "Type this number on the device, then press Enter there.":
        "Tastați acest număr pe dispozitiv, apoi apăsați Enter acolo.",
    "The device did not accept the code; try again":
        "Dispozitivul nu a acceptat codul; încercați din nou",
    "The device refused to pair": "Dispozitivul a refuzat asocierea",
    "Pairing was cancelled": "Asocierea a fost anulată",
    "Nobody confirmed the pairing in time; try again":
        "Nimeni nu a confirmat asocierea la timp; încercați din nou",
    "The device does not answer; put it in pairing mode and try again":
        "Dispozitivul nu răspunde; puneți-l în modul de asociere și încercați din nou",
    "Another pairing is still running; try again in a moment":
        "O altă asociere este încă în curs; încercați din nou peste puțin timp",
    "Bluetooth pairing could not be confirmed; refresh":
        "Asocierea Bluetooth nu a putut fi confirmată; reîmprospătați",
    "Connect to a hidden network…": "Conectare la o rețea ascunsă…",
    "Connect to a hidden network": "Conectare la o rețea ascunsă",
    "Hidden network": "Rețea ascunsă",
    "Network name": "Numele rețelei",
    "Password (empty for an open network)": "Parolă (goală pentru o rețea deschisă)",
    "Address and DNS…": "Adresă și DNS…",
    "Address and DNS: {}": "Adresă și DNS: {}",
    "Forget…": "Uită…",
    "Forget {}? The saved password and settings are removed.":
        "Uitați {}? Parola și setările salvate sunt eliminate.",
    "You will be disconnected.": "Veți fi deconectat.",
    "Ethernet {}: {}": "Ethernet {}: {}",
    "No cable connected": "Niciun cablu conectat",
    "Not managed here": "Negestionat aici",
    "Connecting…": "Se conectează…",
    "State unknown": "Stare necunoscută",
    "IPv4 address": "Adresă IPv4",
    "IPv6 address": "Adresă IPv6",
    "IPv6 gateway": "Gateway IPv6",
    "IPv6 DNS servers": "Servere DNS IPv6",
    "Close": "Închide",
    "DNS servers": "Servere DNS",
    "Hardware address": "Adresă hardware",
    "Speed": "Viteză",
    "Address automatic (DHCP)": "Adresă automată (DHCP)",
    "Fixed address": "Adresă fixă",
    "Address with prefix": "Adresă cu prefix",
    "automatic": "automat",
    "Not connected; no address in use.": "Neconectat; nicio adresă în uz.",
    "This connection uses settings that only the network editor can change.":
        "Această conexiune folosește setări pe care doar editorul de rețea le poate modifica.",
    "Enter the exact network name (up to 32 characters)":
        "Introduceți numele exact al rețelei (maximum 32 de caractere)",
    "The Wi-Fi password must contain 8 to 63 characters":
        "Parola Wi-Fi trebuie să aibă între 8 și 63 de caractere",
    "Turn Wi-Fi on first": "Activați mai întâi Wi-Fi",
    "Could not join this network; check its name and password":
        "Nu s-a putut conecta la această rețea; verificați numele și parola",
    "The saved network could not be removed": "Rețeaua salvată nu a putut fi eliminată",
    "Enter DNS servers as addresses, for example 9.9.9.9":
        "Introduceți serverele DNS ca adrese, de exemplu 9.9.9.9",
    "Enter up to six different DNS servers": "Introduceți cel mult șase servere DNS diferite",
    "Enter the address with its prefix, for example 192.168.1.20/24":
        "Introduceți adresa cu prefixul, de exemplu 192.168.1.20/24",
    "This address cannot be used for a computer":
        "Această adresă nu poate fi folosită pentru un computer",
    "Enter the gateway as an address, for example 192.168.1.1":
        "Introduceți gateway-ul ca adresă, de exemplu 192.168.1.1",
    "The gateway must be another address in the same network":
        "Gateway-ul trebuie să fie o altă adresă din aceeași rețea",
    "The network did not come up with these settings; the old ones are back":
        "Rețeaua nu a pornit cu aceste setări; cele vechi au fost restabilite",
    "The new network settings failed and the old ones could not be restored; check this connection":
        "Noile setări de rețea au eșuat, iar cele vechi nu au putut fi restaurate; verificați "
        "această conexiune",
    "Unable to load Luna icon {}": "Nu se poate încărca pictograma Luna {}",
    "Desktop wallpaper": "Fundal desktop",
    "Choose a bundled original wallpaper or your own image file. Changes apply immediately to "
    "this RiceBowl session and are remembered for future logins.":
        "Alegeți un fundal original inclus sau propriul fișier imagine. Modificările se aplică "
        "imediat în această sesiune RiceBowl și sunt păstrate pentru autentificările viitoare.",
    "Rolling Hills": "Dealuri line",
    "Classic Teal": "Turcoaz clasic",
    "Glass Blue": "Albastru sticlă",
    "Glass Night": "Noapte de sticlă",
    "Aurora Day": "Aurora de zi",
    "Aurora Night": "Aurora de noapte",
    "Pastel": "Pastel",
    "Green Future": "Viitor verde",
    "Ten Blue": "Albastru Ten",
    "Ten Midnight": "Ten miezul nopții",
    "Meridian Day": "Meridian de zi",
    "Meridian Night": "Meridian de noapte",
    "Phantom Crimson": "Phantom purpuriu",
    "Wallpaper position": "Poziția fundalului",
    "Fill screen": "Umple ecranul",
    "Fit inside screen": "Încadrează în ecran",
    "Stretch": "Întinde",
    "Center": "Centrat",
    "Tile": "Mozaic",
    "Choose wallpaper": "Alegeți fundalul",
    "Images (PNG, JPEG, WebP)": "Imagini (PNG, JPEG, WebP)",
    "Images, videos and GIFs": "Imagini, videoclipuri și GIF-uri",
    "A video or GIF plays as a live wallpaper in a loop, without sound. It pauses while the desktop is covered or the screen is off.":
        "Un videoclip sau GIF rulează în buclă ca fundal animat, fără sunet. Se oprește cât timp desktopul este acoperit sau ecranul este stins.",
    "Video wallpapers need ffmpeg. Install the ffmpeg package.":
        "Fundalurile video au nevoie de ffmpeg. Instalați pachetul ffmpeg.",
    "ffmpeg cannot play this video": "ffmpeg nu poate reda acest videoclip",
    "Browse image…": "Răsfoiește…",
    "Apply wallpaper now": "Aplică fundalul acum",
    "Use rice default": "Implicit din rice",
    "Wallpaper applied immediately": "Fundalul a fost aplicat imediat",
    "Wallpaper saved for the next RiceBowl login":
        "Fundalul a fost salvat pentru următoarea autentificare RiceBowl",
    "Date and Time Properties": "Proprietăți dată și oră",
    "Date & Time": "Dată și oră",
    "Time Zone": "Fus orar",
    "Date and time": "Data și ora",
    "Themes and Appearance": "Teme și aspect",
    "Themes": "Teme",
    "Options": "Opțiuni",
    "Regional and Language Options": "Opțiuni regionale și lingvistice",
    "Regional Options": "Opțiuni regionale",
    "Languages": "Limbi",
    "Scan for nearby devices (6 s)": "Caută dispozitive în apropiere (6 s)",
    "No known devices. Click Scan to discover nearby Bluetooth devices.":
        "Niciun dispozitiv cunoscut. Faceți clic pe Scanare pentru a descoperi dispozitivele "
        "Bluetooth din apropiere.",
    "paired": "asociat",
    "not paired": "neasociat",
    "Pair and connect": "Asociază și conectează",
    "Remove": "Elimină",
    "Night Light": "Lumină de noapte",
    "Install wlsunset or gammastep to enable Night Light.":
        "Instalați wlsunset sau gammastep pentru a activa Lumina de noapte.",
    "Night Light color temperature": "Temperatura de culoare a luminii de noapte",
    "Turn Night Light on": "Activează lumina de noapte",
    "Turn Night Light off": "Oprește lumina de noapte",
    "Screenshot tools": "Instrumente de capturare",
    "Install grim (and slurp for regions) to take screenshots.":
        "Instalați grim (și slurp pentru zone) pentru a face capturi de ecran.",
    "Full screenshot (Pictures)": "Captură completă (Imagini)",
    "Region screenshot (Pictures)": "Captură de zonă (Imagini)",
    "Full screenshot to clipboard": "Ecran complet în clipboard",
    "Screenshot saved: {}": "Captură de ecran salvată: {}",
    "Screenshot copied to clipboard": "Captură de ecran copiată în clipboard",
    "Safely Remove Hardware": "Eliminare sigură hardware",
    "No removable USB drives are currently connected.":
        "Nu este conectată momentan nicio unitate USB amovibilă.",
    "Safely eject {}": "Scoate în siguranță {}",
    "Rotate screen 90° (tablet)": "Rotește ecranul 90° (tabletă)",
    "Reset screen to 0°": "Readu ecranul la 0°",
    "Keep scale 1 and do not suggest again": "Păstrează scalarea 1 și nu mai sugera",
    "Keep these display settings": "Păstrează aceste setări de afișare",
    "Monitor settings kept and saved for future logins":
        "Setările monitorului păstrate și salvate pentru autentificările viitoare",
    "Open Display & Wallpaper settings…": "Deschide setările Ecran și fundal…",
    "Keep this monitor layout": "Păstrează această dispunere",
    "Display trial: {}. {}": "Test de afișare: {}. {}",
    "Monitor trial started. Confirm before the 18-second timeout.":
        "Testul monitorului a început. Confirmați înainte de expirarea celor 18 secunde.",
    "Monitor guard unavailable. Await its automatic rollback.":
        "Protecția monitorului indisponibilă. Așteptați revenirea automată.",
    "Display guard unavailable; wait for its automatic rollback: {}":
        "Protecția afișării indisponibilă; așteptați revenirea automată: {}",
    "Confirmation sent. Verifying the display layout…":
        "Confirmare trimisă. Se verifică dispunerea ecranelor…",
    "Confirmation sent; checking the display guard…":
        "Confirmare trimisă; se verifică protecția afișării…",
    "Could not confirm; automatic rollback remains active: {}":
        "Nu s-a putut confirma; revenirea automată rămâne activă: {}",
    "Cannot confirm: ": "Nu se poate confirma: ",
    "Cannot show the monitor confirmation window":
        "Fereastra de confirmare a monitorului nu poate fi afișată",
    "Display confirmation requires a full RiceBowl login":
        "Confirmarea afișării necesită o autentificare RiceBowl completă",
    "RiceBowl · Confirm monitor layout": "RiceBowl · Confirmare dispunere monitoare",
    "Confirm and keep the complete monitor layout":
        "Confirmați și păstrați întreaga dispunere a monitoarelor",
    "Confirm the saved layout within 18 seconds, or it will roll back.":
        "Confirmați dispunerea salvată în 18 secunde, altfel va fi anulată.",
    "The saved monitor layout was tried automatically. Keep it within 18 seconds or it will be "
    "restored.":
        "Dispunerea salvată a monitoarelor a fost testată automat. Păstrați-o în 18 secunde, "
        "altfel va fi restaurată cea anterioară.",
    "Saved monitor layout": "Dispunere salvată a monitoarelor",
    "Saved monitor layout unavailable: {}": "Dispunerea salvată a monitoarelor indisponibilă: {}",
    "No monitor layout has been saved.": "Nu a fost salvată nicio dispunere a monitoarelor.",
    "Monitor layout: ": "Dispunerea monitoarelor: ",
    "Current layout: {}": "Dispunere curentă: {}",
    "Save current layout as preset": "Salvează dispunerea curentă ca presetare",
    "Forget saved monitor layout": "Uită dispunerea salvată a monitoarelor",
    "Try entire saved monitor layout": "Testează întreaga dispunere salvată",
    "Try saved layout on ": "Testează dispunerea salvată pe ",
    "Full restore unavailable: ": "Restaurare completă indisponibilă: ",
    "Enable next-login monitor trial": "Activează testul la următoarea autentificare",
    "Disable next-login monitor trial": "Dezactivează testul la următoarea autentificare",
    "Needs administrator authorization. The running session keeps its layout until you log in "
    "again.":
        "Necesită autorizare de administrator. Sesiunea curentă își păstrează aranjamentul până "
        "la următoarea autentificare.",
    "Save the current arrangement as a private preset. At every RiceBowl login it is re-applied "
    "before the panel starts when exactly the same monitors are connected; a different set of "
    "monitors is left untouched. Trying a layout yourself always needs a guarded trial and "
    "confirmation.":
        "Salvați aranjarea curentă ca presetare privată. La fiecare autentificare RiceBowl este "
        "reaplicată înainte de pornirea panoului, când sunt conectate exact aceleași monitoare; "
        "un alt set de monitoare rămâne neatins. Testarea unei dispuneri de către dumneavoastră "
        "necesită întotdeauna o probă protejată și confirmare.",
    "Optional fallback: if the saved layout cannot be re-applied at login, offer it as a trial to "
    "confirm within 18 seconds. Otherwise the original arrangement returns.":
        "Variantă opțională de rezervă: dacă dispunerea salvată nu poate fi reaplicată la "
        "autentificare, este oferită ca test de confirmat în 18 secunde. Altfel revine aranjarea "
        "inițială.",
    "The current user is not in the account database":
        "Utilizatorul curent nu se află în baza de date a conturilor",
    "No terminal with passwd is available; run passwd in a terminal":
        "Nu este disponibil niciun terminal cu passwd; rulați passwd într-un terminal",
    "Could not start the terminal": "Terminalul nu a putut fi pornit",
    "No update tool (Update Manager, Software) is installed":
        "Nu este instalat niciun instrument de actualizare (Manager de actualizări, Software)",
    "Could not start the update tool": "Instrumentul de actualizare nu a putut fi pornit",
    "The CUPS print service is not running": "Serviciul de imprimare CUPS nu rulează",
    "Choose a listed printer": "Alegeți o imprimantă din listă",
    "That printer is no longer available; refresh":
        "Imprimanta nu mai este disponibilă; reîmprospătați",
    "The default printer changed; refresh before applying":
        "Imprimanta implicită s-a schimbat; reîmprospătați înainte de aplicare",
    "Default printer may have changed; verification failed":
        "Imprimanta implicită poate că s-a schimbat; verificarea a eșuat",
    "No printer setup tool (system-config-printer) is installed":
        "Nu este instalat niciun instrument de configurare a imprimantei (system-config-printer)",
    "Could not start the printer setup tool":
        "Instrumentul de configurare a imprimantei nu a putut fi pornit",
    "System Locale": "Setări regionale",
    "No keyboard layouts are available": "Nu este disponibil niciun aranjament de tastatură",
    "Choose a listed keyboard layout": "Alegeți un aranjament de tastatură din listă",
    "That keyboard layout is not offered by this system":
        "Acest aranjament de tastatură nu este oferit de sistem",
    "Keyboard layout changed; refresh before applying":
        "Aranjamentul tastaturii s-a schimbat; reîmprospătați înainte de aplicare",
    "Keyboard layout may have changed; verification failed":
        "Aranjamentul tastaturii poate că s-a schimbat; verificarea a eșuat",
    "Saved monitor layout changed; refresh before replacing":
        "Aranjamentul salvat al monitoarelor s-a schimbat; reîmprospătați înainte de înlocuire",
    "Save a monitor layout before enabling login restoration":
        "Salvați un aranjament al monitoarelor înainte de a activa restaurarea la autentificare",
    "Automatic monitor trial setting changed; refresh first":
        "Setarea testului automat al monitoarelor s-a schimbat; reîmprospătați mai întâi",
    "Saved layout does not match the connected enabled monitors":
        "Aranjamentul salvat nu corespunde monitoarelor conectate și activate",
    "Saved monitor mode is no longer available":
        "Modul salvat al monitorului nu mai este disponibil",
    "Saved monitor layout is already active": "Aranjamentul salvat al monitoarelor este deja activ",
    "Monitor restore is restricted to the active RiceBowl session":
        "Restaurarea monitoarelor este posibilă doar în sesiunea RiceBowl activă",
    "Saved monitor layout changed; refresh before restoring":
        "Aranjamentul salvat al monitoarelor s-a schimbat; reîmprospătați înainte de restaurare",
    "Could not start the independent monitor restore guard":
        "Protecția independentă de restaurare a monitoarelor nu a putut fi pornită",
    "Another monitor change is pending": "O altă modificare a monitoarelor este în așteptare",
    "Monitor topology changed; nothing applied":
        "Configurația monitoarelor s-a schimbat; nu s-a aplicat nimic",
    "Trying all saved monitor settings": "Se încearcă toate setările salvate ale monitoarelor",
    "Monitor restore was interrupted": "Restaurarea monitoarelor a fost întreruptă",
    "Monitor restore could not be verified": "Restaurarea monitoarelor nu a putut fi verificată",
    "Full monitor layout does not match the preset":
        "Aranjamentul complet al monitoarelor nu corespunde presetării",
    "Confirm the entire layout within 18 seconds": "Confirmați întregul aranjament în 18 secunde",
    "Full monitor layout confirmed": "Aranjamentul complet al monitoarelor a fost confirmat",
    "Output refresh rejected": "Reîmprospătarea ieșirii a fost respinsă",
    "Layout kept; restart RiceBowl to refresh the panel":
        "Aranjament păstrat; reporniți RiceBowl pentru a reîmprospăta bara de activități",
    "Original full monitor layout could not be verified":
        "Aranjamentul original complet al monitoarelor nu a putut fi verificat",
    "Cannot verify full rollback: {}": "Revenirea completă nu poate fi verificată: {}",
    "Full original layout restored": "Aranjamentul original a fost restaurat complet",
    "Luna settings changed elsewhere; refresh before saving":
        "Setările Luna au fost modificate în altă parte; reîmprospătați înainte de salvare",
    "Taskbar settings changed elsewhere; reload":
        "Setările barei de activități au fost modificate în altă parte; reîncărcați",
    "Unsupported Luna clock format": "Format de ceas Luna neacceptat",
    "Choose a layout code such as de or us": "Alegeți un cod de aranjament, de exemplu de sau us",
    "Cannot read the session keyboard settings":
        "Setările de tastatură ale sesiunii nu pot fi citite",
    "timedatectl is not installed": "timedatectl nu este instalat",
    "System time service is unavailable or timed out":
        "Serviciul de oră al sistemului nu este disponibil sau nu a răspuns la timp",
    "System time service denied the request or returned invalid data":
        "Serviciul de oră al sistemului a refuzat cererea sau a returnat date nevalide",
    "System time service returned invalid data":
        "Serviciul de oră al sistemului a returnat date nevalide",
    "This system does not offer automatic time synchronization":
        "Acest sistem nu oferă sincronizarea automată a orei",
    "Automatic time state changed; refresh before applying":
        "Starea orei automate s-a schimbat; reîmprospătați înainte de aplicare",
    "Automatic time is enabled; disable it and refresh first":
        "Ora automată este activată; dezactivați-o și reîmprospătați mai întâi",
    "Choose a supported timezone": "Alegeți un fus orar acceptat",
    "System timezone changed; refresh before applying":
        "Fusul orar al sistemului s-a schimbat; reîmprospătați înainte de aplicare",
    "No supported settings application is installed":
        "Nu este instalată nicio aplicație de setări acceptată",
    "Could not start the installed settings application":
        "Aplicația de setări instalată nu a putut fi pornită",
    "NetworkManager nmcli is not installed": "NetworkManager nmcli nu este instalat",
    "NetworkManager is unavailable or timed out":
        "NetworkManager nu este disponibil sau nu a răspuns la timp",
    "NetworkManager denied the request or returned invalid data":
        "NetworkManager a refuzat cererea sau a returnat date nevalide",
    "NetworkManager returned invalid radio state":
        "NetworkManager a returnat o stare radio nevalidă",
    "pactl is not installed": "pactl nu este instalat",
    "Audio server is unreachable or timed out":
        "Serverul audio nu poate fi accesat sau nu a răspuns la timp",
    "Audio server rejected the requested operation": "Serverul audio a respins operația cerută",
    "Default audio device is unavailable": "Dispozitivul audio implicit nu este disponibil",
    "Selected audio device is not available": "Dispozitivul audio selectat nu este disponibil",
    "Default audio device changed since review":
        "Dispozitivul audio implicit s-a schimbat de la verificare",
    "Keyboard shortcuts": "Comenzi rapide",
    "Input method for typing other scripts": "Metodă de introducere pentru alte sisteme de scriere",
    "Input method": "Metodă de introducere",
    "Automatic (only what you start at login)": "Automat (doar ce porniți la autentificare)",
    "None": "Niciuna",
    "Save input method": "Salvează metoda de introducere",
    "Select an input method first": "Selectați mai întâi o metodă de introducere",
    "Input method saved; applies at next login":
        "Metodă de introducere salvată; se aplică la următoarea autentificare",
    "No input-method program (fcitx5 or IBus) is installed, so programs are not told about one. "
    "Install fcitx5 or ibus to type Chinese, Japanese or Korean.":
        "Nu este instalat niciun program de introducere (fcitx5 sau IBus), așa că programelor nu "
        "li se indică niciunul. Instalați fcitx5 sau ibus pentru a scrie în chineză, japoneză sau "
        "coreeană.",
    "Applies at the next login. The chosen program is started with the session unless you already "
    "start it from Startup applications.":
        "Se aplică la următoarea autentificare. Programul ales este pornit odată cu sesiunea, "
        "dacă nu îl porniți deja din aplicațiile de pornire.",
    "View, customize or disable session keybinds":
        "Vizualizați, personalizați sau dezactivați comenzile rapide ale sesiunii",
    "Filter programs...": "Filtrați programele...",
    "Filter programs": "Filtrați programele",
    "Choose which installed program opens web links, e-mail, folders and the terminal. "
    "Recommended programs appear first, followed by all other installed applications. Saved to "
    "~/.config/mimeapps.list; other entries stay.":
        "Alegeți ce program instalat deschide linkurile web, e-mailurile, dosarele și terminalul. "
        "Programele recomandate apar primele, urmate de toate celelalte aplicații instalate. Se "
        "salvează în ~/.config/mimeapps.list; celelalte intrări rămân.",
    "Customize session keyboard shortcuts using labwc key syntax (modifiers C=Ctrl, A=Alt, "
    "S=Shift, W=Super, e.g. W-e or Super_L; leave empty to disable). Saved to "
    "~/.config/ricebowl/hotkeys.json and applied live without touching ~/.config/labwc.":
        "Personalizați comenzile rapide ale sesiunii folosind sintaxa labwc (modificatori C=Ctrl, "
        "A=Alt, S=Shift, W=Super, de ex. W-e sau Super_L; lăsați gol pentru dezactivare). Se "
        "salvează în ~/.config/ricebowl/hotkeys.json și se aplică pe loc, fără a modifica "
        "~/.config/labwc.",
    "Reset": "Resetează",
    "Disable": "Dezactivează",
    "Save and apply shortcuts": "Salvează și aplică comenzile",
    "Reset all to defaults": "Resetează totul la implicit",
    "Keyboard shortcuts saved and applied to running labwc.":
        "Comenzi rapide salvate și aplicate în labwc.",
    "Keyboard shortcuts saved to ~/.config/ricebowl/hotkeys.json.":
        "Comenzi rapide salvate în ~/.config/ricebowl/hotkeys.json.",
    "Computer locked": "Computer blocat",
    "Type your password and press Enter.": "Tastați parola și apăsați Enter.",
    "Your programs are still running.": "Programele dumneavoastră rulează în continuare.",
    "Enter unlocks, Esc clears what you typed. A wrong password and Caps Lock are shown in the "
    "ring.":
        "Enter deblochează, Esc șterge ce ați tastat. O parolă greșită și Caps Lock sunt indicate "
        "în inel.",
    "User": "Utilizator",
    "Screen not locked": "Ecran neblocat",
    "swaylock is unavailable; screen not locked":
        "swaylock nu este disponibil; ecranul nu a fost blocat",
    "swaylock failed; screen lock not confirmed":
        "swaylock a eșuat; blocarea ecranului nu a fost confirmată",
    "Screen locking is available only in a full RiceBowl Wayland session":
        "Blocarea ecranului este disponibilă doar într-o sesiune completă RiceBowl Wayland",
    "Network Connections": "Conexiuni de rețea",
    "Wireless": "Fără fir",
    "Connections": "Conexiuni",
    "Wi-Fi radio": "Radio Wi-Fi",
    "Advanced network tools": "Instrumente de rețea avansate",
    "Bluetooth Devices Properties": "Proprietăți dispozitive Bluetooth",
    "Devices": "Dispozitive",
    "Bluetooth adapter": "Adaptor Bluetooth",
    "Notification Properties": "Proprietăți notificări",
    "General": "General",
    "Appearance": "Aspect",
    "Notification service": "Serviciul de notificări",
    "User Account Properties": "Proprietăți cont de utilizator",
    "Account": "Cont",
    "Password": "Parolă",
    "Automatic Updates Properties": "Proprietăți actualizări automate",
    "Install": "Instalează",
    "Install updates": "Instalează actualizările",
    "Printers and Faxes Properties": "Proprietăți imprimante și faxuri",
    "Hardware": "Hardware",
    "Default Programs Properties": "Proprietăți programe implicite",
    "Web and e-mail": "Web și e-mail",
    "Files and terminal": "Fișiere și terminal",
    "Keyboard Shortcuts Properties": "Proprietăți comenzi rapide",
    "Shortcuts": "Comenzi rapide",
    "About shortcut syntax": "Despre sintaxa comenzilor",
    "Session shortcuts": "Comenzile rapide ale sesiunii",
    "Help and Support Center": "Centrul de ajutor și asistență",
    "Tools and settings": "Instrumente și setări",
    "Taskbar and Start Menu Properties": "Proprietăți bară de activități și meniu Start",
    "Taskbar": "Bara de activități",
    "Related": "Înrudite",
    "Screen reader": "Cititor de ecran",
    "GTK text scale (GTK apps only)": "Scalare text GTK (doar aplicații GTK)",
    "Add PEAP/TTLS Wi-Fi only with the server domain supplied by your administrator. The system "
    "CA store or a chosen CA file must verify the server. Passwords are not saved by RiceSpice.":
        "Adăugați o rețea Wi-Fi PEAP/TTLS numai cu domeniul serverului furnizat de administrator. "
        "Serverul trebuie verificat prin depozitul CA al sistemului sau printr-un fișier CA ales. "
        "RiceSpice nu salvează parolele.",
    "Import OpenVPN / WireGuard profile…": "Importă profil OpenVPN / WireGuard…",
    "Advanced certificate/VPN settings (NetworkManager)…":
        "Setări avansate certificate/VPN (NetworkManager)…",
    "connected": "conectat",
    "disconnected": "deconectat",
    "enabled": "activat",
    "Cursor themes can ignore requested sizes. Text scaling uses GDK_DPI_SCALE and does not scale "
    "Qt, Electron or the native RicePlate panel. Screen readers and magnification still require "
    "dedicated assistive tools.":
        "Temele de cursor pot ignora dimensiunile cerute. Scalarea textului folosește "
        "GDK_DPI_SCALE și nu scalează Qt, Electron sau panoul nativ RicePlate. Cititoarele de "
        "ecran și mărirea necesită în continuare instrumente de asistare dedicate.",
    "Orca is installed. When enabled, RiceBowl starts it only in a full, non-nested login "
    "session. Native RicePlate still needs an accessibility bridge and physical AT testing.":
        "Orca este instalat. Când este activat, RiceBowl îl pornește doar într-o sesiune de "
        "autentificare completă, neimbricată. Panoul nativ RicePlate necesită încă o punte de "
        "accesibilitate și teste cu tehnologii asistive reale.",
    "Orca is not installed. When enabled, RiceBowl starts it only in a full, non-nested login "
    "session. Native RicePlate still needs an accessibility bridge and physical AT testing.":
        "Orca nu este instalat. Când este activat, RiceBowl îl pornește doar într-o sesiune de "
        "autentificare completă, neimbricată. Panoul nativ RicePlate necesită încă o punte de "
        "accesibilitate și teste cu tehnologii asistive reale.",
    "Opens {} running passwd. Type the password into that prompt; RiceBowl never sees it.":
        "Deschide {} cu passwd. Tastați parola în acel prompt; RiceBowl nu o vede niciodată.",
    "{} update(s) pending": "{} actualizări în așteptare",
    "web browser": "browser web",
    "e-mail": "e-mail",
    "file manager": "manager de fișiere",
    "terminal": "terminal",
    "next Luna login": "la următoarea autentificare Luna",
    "console keymap": "harta tastaturii consolei",
    "(unset)": "(nesetat)",
    "unset": "nesetat",
    "n/a": "n/a",
    "This session: programs are not told about an input method.":
        "Această sesiune: programelor nu li se indică nicio metodă de introducere.",
    "no RiceBowl rice (not in a RiceBowl Wayland session)":
        "niciun rice RiceBowl (nu sunteți într-o sesiune RiceBowl Wayland)",
    "(running)": "(rulează)",
    " (default, nothing saved yet)": " (implicit, nimic salvat încă)",
    "(not installed)": "(neinstalat)",
    "Search": "Căutare",
    "For EAP-TLS/client certificates and advanced VPN protocols, install NetworkManager's "
    "connection editor.":
        "Pentru EAP-TLS/certificate client și protocoale VPN avansate, instalați editorul de "
        "conexiuni NetworkManager.",
    "…and {} more": "…și încă {}",
    "Open Start Menu": "Deschide meniul Start",
    "Open Start Menu (Super)": "Deschide meniul Start (Super)",
    "Show Desktop": "Afișează biroul",
    "Open Explorer / Files": "Deschide Explorer / Fișiere",
    "Run Dialog": "Dialogul Executare",
    "Lock Screen": "Blochează ecranul",
    "Open Terminal": "Deschide terminalul",
    "App Launcher": "Lansator de aplicații",
    "Minimize All Windows": "Minimizează toate ferestrele",
    "Restore Minimized Windows": "Restaurează ferestrele minimizate",
    "Screenshot (Screen)": "Captură de ecran (ecran)",
    "Screenshot (Window)": "Captură de ecran (fereastră)",
    "Switch Keyboard Layout": "Schimbă aranjamentul tastaturii",
    "Task Manager": "Manager activități",
    "Super + arrow puts a window into one half of the screen. A second arrow takes it into "
    "the corner: first up, then left.":
        "Super + săgeată așază o fereastră într-o jumătate a ecranului. A doua săgeată o duce în colț: întâi sus, apoi stânga.",
    "Snap Window to Left Half": "Fixează fereastra în stânga",
    "Snap Window to Right Half": "Fixează fereastra în dreapta",
    "Snap Window to Top Half": "Fixează fereastra sus",
    "Snap Window to Bottom Half": "Fixează fereastra jos",
    "System Settings": "Setări de sistem",
    "Wi-Fi": "Wi-Fi",
    "Wireless radio and nearby networks": "Radio wireless și rețele din apropiere",
    "Adapter power and paired devices": "Alimentarea adaptorului și dispozitive asociate",
    "Wired and wireless connectivity": "Conectivitate prin cablu și fără fir",
    "Notification banners and Do Not Disturb": "Bannere de notificare și Nu deranja",
    "Output volume, mute, and audio devices": "Volum de ieșire, mut și dispozitive audio",
    "Focus": "Concentrare",
    "Do Not Disturb and notification silencing":
        "Nu deranja și dezactivarea sunetului notificărilor",
    "Monitors, scaling, and arrangement": "Monitoare, scalare și aranjare",
    "Wallpaper": "Fundal",
    "Light/Dark appearance and desktop wallpaper": "Aspect luminos/întunecat și fundalul biroului",
    "Desktop & Screen Saver": "Birou și protector ecran",
    "On: this computer can be found and connect to devices":
        "Activat: acest computer poate fi găsit și se poate conecta la dispozitive",
    "Bluetooth is off": "Bluetooth este oprit",
    "Turn Bluetooth on to see and connect devices.":
        "Activați Bluetooth pentru a vedea și conecta dispozitive.",
    "Scan (6 s)": "Scanează (6 s)",
    "Nearby devices": "Dispozitive din apropiere",
    "Searches for devices that are in pairing mode.":
        "Caută dispozitive aflate în modul de asociere.",
    "No devices": "Niciun dispozitiv",
    "Put a device in pairing mode, then scan.":
        "Puneți un dispozitiv în modul de asociere, apoi scanați.",
    "Not connected": "Neconectat",
    "Not paired": "Neasociat",
    "Printing is unavailable": "Imprimarea nu este disponibilă",
    ". Start the CUPS print service (cups.service) to see and add printers.":
        ". Porniți serviciul de imprimare CUPS (cups.service) pentru a vedea și adăuga imprimante.",
    "Print queues and the default printer": "Cozile de imprimare și imprimanta implicită",
    "No printers": "Nicio imprimantă",
    "No print queue is set up yet. Use Add Printer to find one.":
        "Nu este configurată încă nicio coadă de imprimare. Folosiți „Adaugă imprimantă” pentru a "
        "găsi una.",
    "Idle": "Inactivă",
    "Ready": "Pregătită",
    "Printing": "Imprimă",
    "Disabled": "Dezactivată",
    "Add Printer": "Adaugă imprimantă",
    "Add Printer…": "Adaugă imprimantă…",
    "No printer setup tool (system-config-printer) is installed, so printers cannot be added from "
    "here.":
        "Nu este instalat niciun instrument de configurare a imprimantei (system-config-printer), "
        "așa că imprimantele nu pot fi adăugate de aici.",
    "Opens the system printer setup, which finds network printers and installs drivers.":
        "Deschide configurarea imprimantelor din sistem, care găsește imprimante de rețea și "
        "instalează drivere.",
    "{} launch requested": "Se pornește {}",
    "Profile": "Profil",
    "Login Items": "Elemente de pornire",
    "These programs start when you log in to the RiceBowl desktop. Switching one off writes a "
    "private override; system files are never edited.":
        "Aceste programe pornesc când vă autentificați în mediul RiceBowl. Dezactivarea unuia "
        "scrie o suprascriere privată; fișierele de sistem nu sunt modificate niciodată.",
    "Change Picture…": "Schimbă poza…",
    "Remove Picture": "Elimină poza",
    "Open your profile": "Deschide profilul",
    "Shown on the lock screen. The login screen keeps its own picture.":
        "Afișată pe ecranul de blocare. Ecranul de autentificare își păstrează propria poză.",
    "User name": "Nume de utilizator",
    "Groups": "Grupuri",
    "Change Password…": "Schimbă parola…",
    "Opens a terminal running passwd. RiceBowl never sees the password.":
        "Deschide un terminal care rulează passwd. RiceBowl nu vede niciodată parola.",
    "Login Items unavailable: {}": "Elemente de pornire indisponibile: {}",
    "No login items": "Niciun element de pornire",
    "Login item saved": "Element de pornire salvat",
    "Login item name": "Numele elementului de pornire",
    "Login item command": "Comanda elementului de pornire",
    "Add": "Adaugă",
    "Not a valid login item": "Element de pornire nevalid",
    "That login item no longer exists": "Acest element de pornire nu mai există",
    "The login item file is too large": "Fișierul elementului de pornire este prea mare",
    "Could not read the login item: {}": "Elementul de pornire nu a putut fi citit: {}",
    "The login item file is not a desktop entry":
        "Fișierul elementului de pornire nu este o intrare desktop",
    "Could not save the login item: {}": "Elementul de pornire nu a putut fi salvat: {}",
    "Enter a name": "Introduceți un nume",
    "Enter a command that can be started directly":
        "Introduceți o comandă care poate fi pornită direct",
    "Only items added here can be removed; switch others off instead":
        "Doar elementele adăugate aici pot fi eliminate; pe celelalte dezactivați-le",
    "Could not remove the login item: {}": "Elementul de pornire nu a putut fi eliminat: {}",
    "Your home folder is not known": "Dosarul dumneavoastră personal nu este cunoscut",
    "Choose an image file": "Alegeți un fișier imagine",
    "That image is larger than 24 MB": "Imaginea este mai mare de 24 MB",
    "That image is too small": "Imaginea este prea mică",
    "That file is not a usable PNG, JPEG or WebP image":
        "Fișierul nu este o imagine PNG, JPEG sau WebP utilizabilă",
    "~/.face is a link; remove it first": "~/.face este o legătură; eliminați-o mai întâi",
    "Could not save the picture: {}": "Poza nu a putut fi salvată: {}",
    "Could not remove the picture: {}": "Poza nu a putut fi eliminată: {}",
    "Accent colour": "Culoare de accent",
    "Accent colour saved": "Culoare de accent salvată",
    "Window buttons": "Butoanele ferestrei",
    "Window buttons saved": "Poziția butoanelor ferestrei a fost salvată",
    "Window buttons must be left or right": "Butoanele ferestrei trebuie să fie la stânga sau la dreapta",
    "Places close, minimize and maximize buttons on the left or right across windows, GTK/Electron apps and Waterfox/Firefox (restart open browser windows to apply).": "Plasează butoanele de închidere, minimizare și maximizare la stânga sau la dreapta în ferestre, aplicații GTK/Electron și Waterfox/Firefox (repornește ferestrele browserului pentru a aplica).",
    "Places buttons on the left or right in GTK/Electron apps and Waterfox/Firefox (restart open browser windows). Server-side window titlebars stay on the right under labwc 0.7.x (left requires labwc 0.8+).": "Plasează butoanele la stânga sau la dreapta în aplicații GTK/Electron și Waterfox/Firefox (repornește ferestrele browserului). Barele de titlu desenate de server rămân la dreapta în labwc 0.7.x (stânga necesită labwc 0.8+).",
    "Reduce motion": "Redu animațiile",
    "Unknown appearance switch: {}": "Comutator de aspect necunoscut: {}",
    "Reduce transparency": "Redu transparența",
    "Appearance switch saved": "Comutator de aspect salvat",
    "Menus, the Dock and Launchpad change at once instead of animating. Applies immediately to "
    "the desktop shell; windows are moved by the compositor, which RiceBowl does not animate.":
        "Meniurile, Dock și Launchpad se schimbă instantaneu, fără animație. Se aplică imediat în "
        "shell-ul biroului; ferestrele sunt mutate de compozitor, pe care RiceBowl nu îl animează.",
    "Menu bar, Dock, menus and panels use solid colours instead of the tinted wallpaper. This is "
    "a pre-tinted look, not live blur, and windows behind a panel are never blurred.":
        "Bara de meniu, Dock, meniurile și panourile folosesc culori pline în locul fundalului "
        "nuanțat. Este un aspect pre-nuanțat, nu o estompare în timp real, iar ferestrele din "
        "spatele unui panou nu sunt niciodată estompate.",
    "Applies at once to the menu bar, Dock, menus and panels of the desktop shell; this window "
    "follows the next time it opens. GTK and Qt apps keep their own blue accent: they are themed "
    "by their own toolkit.":
        "Se aplică imediat barei de meniu, Dock, meniurilor și panourilor din shell-ul biroului; "
        "această fereastră le urmează la următoarea deschidere. Aplicațiile GTK și Qt își "
        "păstrează accentul albastru: sunt tematizate de propriul toolkit.",
    "Blue": "Albastru",
    "Purple": "Mov",
    "Pink": "Roz",
    "Red": "Roșu",
    "Orange": "Portocaliu",
    "Yellow": "Galben",
    "Green": "Verde",
    "Graphite": "Grafit",
    "Accent must be a #rrggbb colour": "Accentul trebuie să fie o culoare #rrggbb",
    "Power Mode": "Mod de alimentare",
    "This computer runs on mains power only, or the system does not report a battery.":
        "Acest computer funcționează doar de la rețea sau sistemul nu raportează nicio baterie.",
    "Battery level": "Nivelul bateriei",
    "Usage history is not recorded, so no graph is shown.":
        "Istoricul de utilizare nu este înregistrat, deci nu se afișează niciun grafic.",
    "No supported power-profile service is available.":
        "Nu este disponibil niciun serviciu acceptat de profiluri de alimentare.",
    "Lock the current desktop": "Blochează biroul curent",
    "Sleep…": "Suspendare…",
    "Put the computer to sleep": "Suspendă computerul",
    "Custom Shortcuts": "Comenzi rapide proprii",
    "Add a key combination that starts a program, for example W-e and \"foot\". Keys use the "
    "labwc syntax (C=Ctrl, A=Alt, S=Shift, W=Super). The command is started directly, without "
    "shell syntax such as pipes. Keys this rice already uses are refused.":
        "Adăugați o combinație de taste care pornește un program, de exemplu W-e și \"foot\". "
        "Tastele folosesc sintaxa labwc (C=Ctrl, A=Alt, S=Shift, W=Super). Comanda este pornită "
        "direct, fără sintaxă de shell precum pipe-uri. Tastele deja folosite de acest rice sunt "
        "refuzate.",
    "Key, e.g. W-e": "Tastă, de ex. W-e",
    "Command, e.g. foot": "Comandă, de ex. foot",
    "Shortcut key": "Tastă comandă",
    "Shortcut command": "Comanda asociată",
    "Add Shortcut": "Adaugă comandă rapidă",
    "Apply custom shortcuts": "Aplică comenzile proprii",
    "Custom shortcuts saved and applied": "Comenzile rapide proprii au fost salvate și aplicate",
    "Custom shortcuts unavailable: {}": "Comenzi rapide proprii indisponibile: {}",
    "Custom shortcut must be a key and a command":
        "O comandă rapidă proprie necesită o tastă și o comandă",
    "{} is already used by {}": "{} este deja folosită de {}",
    "{} is used twice": "{} este folosită de două ori",
    "Invalid command for {}": "Comandă nevalidă pentru {}",
    "At most {} custom shortcuts are supported":
        "Sunt acceptate cel mult {} comenzi rapide proprii",
    "Unsupported hot-corner dwell time: {}": "Timp de așteptare neacceptat pentru colțul activ: {}",
    "Immediately": "Imediat",
    "Short (0.15 s)": "Scurtă (0,15 s)",
    "Medium (0.4 s)": "Medie (0,4 s)",
    "Long (1 s)": "Lungă (1 s)",
    "Hot Corner delay": "Întârzierea colțului activ",
    "Delay": "Întârziere",
    "Hot Corner saved": "Colț activ salvat",
    "Hot Corner delay saved": "Întârziere colț salvată",
    "How long the pointer must rest in the corner. A delay avoids accidental triggers. Holding a "
    "modifier key is not available: the shell cannot read the keyboard from a screen corner.":
        "Cât timp trebuie să stea indicatorul în colț. O întârziere evită declanșările "
        "accidentale. Menținerea unei taste modificatoare nu este posibilă: shell-ul nu poate "
        "citi tastatura dintr-un colț al ecranului.",
    "Alert sound and alert volume": "Sunetul de alertă și volumul alertei",
    "Not available yet: RiceBowl does not ship system sounds, so there is nothing to play or set "
    "here. The output volume above is real.":
        "Încă indisponibil: RiceBowl nu include sunete de sistem, deci aici nu este nimic de "
        "redat sau setat. Volumul de ieșire de mai sus este real.",
    "Input level": "Nivel de intrare",
    "Microphone input level": "Nivel microfon",
    "The microphone is only listened to while this tab is open and the meter runs. Nothing is "
    "recorded or saved.":
        "Microfonul este ascultat doar cât timp această filă este deschisă și indicatorul "
        "rulează. Nimic nu este înregistrat sau salvat.",
    "Time format": "Format oră",
    "Shown in the menu bar clock and applied as soon as you choose it. The first day of the week "
    "is not configurable yet.":
        "Afișat în ceasul din bara de meniu și aplicat imediat ce îl alegeți. Prima zi a "
        "săptămânii nu poate fi încă configurată.",
    "Back to all preferences": "Înapoi la toate preferințele",
    "Show All preferences": "Afișează toate preferințele",
    "Show All": "Afișează tot",
    "Light and dark variants that switch with the appearance are not available yet. Pick the "
    "matching wallpaper by hand.":
        "Variantele luminoase și întunecate care se schimbă odată cu aspectul nu sunt încă "
        "disponibile. Alegeți manual fundalul potrivit.",
    "Sound Effects": "Efecte sonore",
    "Alert volume": "Volumul alertei",
    "Clipboard History": "Istoric clipboard",
    "Clipboard history unavailable": "Istoricul clipboardului nu este disponibil",
    "Install wl-clipboard (wl-paste and wl-copy) to keep a clipboard history.":
        "Instalați wl-clipboard (wl-paste și wl-copy) pentru a păstra un istoric al clipboardului.",
    "Keep clipboard history": "Păstrează istoricul clipboardului",
    "Emoji & Symbols": "Emoji & simboluri",
    "Search emoji by English name": "Căutați emoji după numele în engleză",
    "Search emoji": "Caută emoji",
    "Skin tone": "Culoarea pielii",
    "Default": "Implicit",
    "Medium-light": "Mediu deschis",
    "Medium-dark": "Mediu închis",
    "Recent": "Recente",
    "Smileys & People": "Fețe și persoane",
    "Animals & Nature": "Animale și natură",
    "Food & Drink": "Mâncare și băutură",
    "Activities": "Activități",
    "Travel & Places": "Călătorii și locuri",
    "Objects": "Obiecte",
    "Symbols": "Simboluri",
    "No emoji match this search.": "Niciun emoji nu corespunde căutării.",
    "Nothing used yet. Pick a category.": "Nimic folosit încă. Alegeți o categorie.",
    "Copied to the clipboard. Paste it with Ctrl+V (typing needs wtype).":
        "Copiat în clipboard. Lipiți cu Ctrl+V (pentru tastare e nevoie de wtype).",
    "Not a known emoji": "Emoji necunoscut",
    "Install wl-clipboard (wl-copy) to insert emoji.":
        "Instalați wl-clipboard (wl-copy) pentru a insera emoji.",
    "Could not put the emoji on the clipboard.": "Emoji-ul nu a putut fi pus în clipboard.",
    "The emoji picker requires GTK 3 and PyGObject":
        "Selectorul de emoji necesită GTK 3 și PyGObject",
    "The emoji picker requires a graphical Wayland display":
        "Selectorul de emoji necesită un ecran grafic Wayland",
    "de emoji takes no options": "de emoji nu acceptă opțiuni",
    "Share nearby": "Partajare în apropiere",
    "LocalSend is not installed": "LocalSend nu este instalat",
    "LocalSend is not installed.": "LocalSend nu este instalat.",
    "Install LocalSend (https://localsend.org) to share with nearby devices, for example with: "
    "flatpak install flathub org.localsend.localsend_app":
        "Instalați LocalSend (https://localsend.org) pentru a partaja cu dispozitivele din "
        "apropiere, de exemplu cu: flatpak install flathub org.localsend.localsend_app",
    "Open LocalSend": "Deschide LocalSend",
    "LocalSend opened": "LocalSend deschis",
    "Share with nearby devices": "Partajează cu dispozitivele din apropiere",
    "Uses LocalSend, an open tool: RiceBowl adds no network protocol. The other device shows its "
    "own accept prompt before anything arrives, unless its owner turned on quick save there.":
        "Folosește LocalSend, un instrument deschis: RiceBowl nu adaugă niciun protocol de rețea. "
        "Celălalt dispozitiv afișează propria cerere de acceptare înainte să sosească ceva, cu "
        "excepția cazului în care proprietarul a activat acolo salvarea rapidă.",
    "Only existing regular files can be shared":
        "Pot fi partajate doar fișiere obișnuite existente",
    "Too many files to share at once": "Prea multe fișiere de partajat deodată",
    "LocalSend could not be started.": "LocalSend nu a putut fi pornit.",
    "left thumb": "degetul mare stâng",
    "left index finger": "arătătorul stâng",
    "left middle finger": "degetul mijlociu stâng",
    "left ring finger": "inelarul stâng",
    "left little finger": "degetul mic stâng",
    "right thumb": "degetul mare drept",
    "right index finger": "arătătorul drept",
    "right middle finger": "degetul mijlociu drept",
    "right ring finger": "inelarul drept",
    "right little finger": "degetul mic drept",
    "Fingerprint": "Amprentă",
    "Fingerprints for unlocking, if your computer has a reader":
        "Amprente pentru deblocare, dacă computerul are un cititor",
    "fprintd is not installed.": "fprintd nu este instalat.",
    "fprintd did not answer.": "fprintd nu a răspuns.",
    "No fingerprint reader was found.": "Nu a fost găsit niciun cititor de amprente.",
    "Fingerprint added.": "Amprentă adăugată.",
    "The fingerprint could not be added.": "Amprenta nu a putut fi adăugată.",
    "The reader cannot store more fingerprints.": "Cititorul nu mai poate stoca alte amprente.",
    "The fingerprint reader reported an error.": "Cititorul de amprente a raportat o eroare.",
    "The fingerprint reader was disconnected.": "Cititorul de amprente a fost deconectat.",
    "Good. Lift your finger and touch the reader again.":
        "Bine. Ridicați degetul și atingeți din nou cititorul.",
    "Scan failed. Try again.": "Scanarea a eșuat. Încercați din nou.",
    "The swipe was too short. Try again.": "Glisarea a fost prea scurtă. Încercați din nou.",
    "Centre your finger on the reader and try again.":
        "Centrați degetul pe cititor și încercați din nou.",
    "Lift your finger and try again.": "Ridicați degetul și încercați din nou.",
    "The fingerprint reader reported an unknown state.":
        "Cititorul de amprente a raportat o stare necunoscută.",
    "Enrolment took too long and was stopped.": "Înregistrarea a durat prea mult și a fost oprită.",
    "The fingerprints could not be removed.": "Amprentele nu au putut fi eliminate.",
    "Not a known finger": "Deget necunoscut",
    "Install fprintd using your system package manager (e.g. apt, pacman, or dnf) to use a "
    "fingerprint reader.":
        "Instalați fprintd cu managerul de pachete al sistemului (de ex. apt, pacman sau dnf) "
        "pentru a folosi un cititor de amprente.",
    "This computer has no fingerprint reader that fprintd supports, or its driver is missing. "
    "Signing in with your password is unchanged.":
        "Acest computer nu are un cititor de amprente acceptat de fprintd sau lipsește driverul. "
        "Autentificarea cu parola rămâne neschimbată.",
    "The fingerprint service did not answer. Signing in with your password is unchanged.":
        "Serviciul de amprente nu a răspuns. Autentificarea cu parola rămâne neschimbată.",
    "Fingerprint reader": "Cititor de amprente",
    "Detected through fprintd.": "Detectat prin fprintd.",
    "Enrolled fingers": "Degete înregistrate",
    "None added yet": "Niciunul adăugat încă",
    "Add fingerprint": "Adaugă amprentă",
    "Add a fingerprint": "Adaugă o amprentă",
    "Touch the reader repeatedly when asked. Nothing is stored by RiceBowl: fprintd keeps the "
    "data.":
        "Atingeți cititorul în mod repetat când vi se cere. RiceBowl nu stochează nimic: fprintd "
        "păstrează datele.",
    "Remove all fingerprints": "Elimină toate amprentele",
    "Remove fingerprints": "Elimină amprentele",
    "Remove all fingerprints?": "Eliminați toate amprentele?",
    "This deletes every fingerprint saved for your account on this computer. You can add them "
    "again later.":
        "Se șterg toate amprentele salvate pentru contul dumneavoastră pe acest computer. Le "
        "puteți adăuga din nou mai târziu.",
    "Fingerprints removed.": "Amprente eliminate.",
    "Use for unlocking": "Folosește la deblocare",
    "Unlocking with a fingerprint is a separate, opt-in system step":
        "Deblocarea cu amprentă este un pas de sistem separat, opțional",
    "Enrolling does not change how you sign in. To let the lock screen and login accept a "
    "fingerprint as well, an administrator runs: sudo "
    "/usr/lib/ricebowl-wayland/bin/ricebowl-fingerprint-pam enable (undo with: sudo "
    "/usr/lib/ricebowl-wayland/bin/ricebowl-fingerprint-pam disable). Your password always keeps "
    "working.":
        "Înregistrarea nu schimbă modul de autentificare. Pentru ca ecranul de blocare și "
        "autentificarea să accepte și o amprentă, un administrator rulează: sudo "
        "/usr/lib/ricebowl-wayland/bin/ricebowl-fingerprint-pam enable (anulare cu: sudo "
        "/usr/lib/ricebowl-wayland/bin/ricebowl-fingerprint-pam disable). Parola dumneavoastră "
        "funcționează în continuare întotdeauna.",
    "Screenshot": "Captură de ecran",
    "Capture": "Capturează",
    "Entire screen": "Tot ecranul",
    "Selection": "Selecție",
    "Window": "Fereastră",
    "Selection and Window: drag a rectangle with the mouse.":
        "Selecție și Fereastră: trageți un dreptunghi cu mouse-ul.",
    "5 seconds": "5 secunde",
    "10 seconds": "10 secunde",
    "Save to": "Salvează în",
    "Screenshots": "Capturi de ecran",
    "Documents": "Documente",
    "Clipboard only": "Doar în clipboard",
    "Also copy saved pictures to the clipboard": "Copiază în clipboard și imaginile salvate",
    "Show the picture in the notification": "Afișează imaginea în notificare",
    "Screenshot options are not valid": "Opțiunile capturii de ecran nu sunt valide",
    "The screenshot panel requires GTK 3 and PyGObject":
        "Panoul de capturi de ecran necesită GTK 3 și PyGObject",
    "The screenshot panel requires a graphical Wayland display":
        "Panoul de capturi de ecran necesită un ecran grafic Wayland",
    "Remembers the last 20 text copies, in memory only: nothing is written to disk and everything "
    "is gone when you log out or turn this off. Copies marked by password managers are never "
    "kept. Images and files are not kept.":
        "Reține ultimele 20 de texte copiate, doar în memorie: nimic nu se scrie pe disc și totul "
        "dispare când vă deconectați sau dezactivați funcția. Copiile marcate de managerele de "
        "parole nu sunt păstrate niciodată. Imaginile și fișierele nu sunt păstrate.",
    "Open clipboard history": "Deschide istoricul clipboardului",
    "Shortcut": "Comandă rapidă",
    "Shift + Super + V opens the history.": "Shift + Super + V deschide istoricul.",
    "Clipboard history is on": "Istoricul clipboardului este activat",
    "Clipboard history is off and was cleared":
        "Istoricul clipboardului este dezactivat și a fost golit",
    "Opening clipboard history": "Se deschide istoricul clipboardului",
    "Auto": "Automat",
    "Appearance mode must be system, light, dark, or auto":
        "Modul de aspect trebuie să fie sistem, luminos, întunecat sau automat",
    "Auto appearance needs two different times as HH:MM":
        "Aspectul automat necesită două ore diferite în format HH:MM",
    "Set Auto times": "Setează orele automate",
    "Auto: dark between": "Automat: întunecat între",
    "With Auto the desktop shell switches to dark at the first time and back at the second, while "
    "it runs. GTK and Qt apps pick the matching look only when the session starts.":
        "În modul automat, shell-ul biroului trece la întunecat la prima oră și revine la a doua, "
        "cât timp rulează. Aplicațiile GTK și Qt preiau aspectul potrivit doar la pornirea "
        "sesiunii.",
    "Auto appearance saved": "Aspect automat salvat",
    "Schedule": "Programare",
    "Times": "Ore",
    "Location": "Locație",
    "Warmth": "Căldură",
    "Night Shift unavailable": "Night Shift indisponibil",
    "Night Shift schedule": "Programare Night Shift",
    "On until turned off": "Activ până la oprire",
    "Custom schedule": "Programare personalizată",
    "Sunset to sunrise": "De la apus la răsărit",
    "Warms the screen colour in the evening to reduce blue light.":
        "Încălzește culorile ecranului seara pentru a reduce lumina albastră.",
    "From": "De la",
    "To": "Până la",
    "Warm from the first time until the second (24 h).":
        "Cald de la prima oră până la a doua (24 h).",
    "Latitude": "Latitudine",
    "Longitude": "Longitudine",
    "Needed for sunset and sunrise. Typed in by you, never looked up.":
        "Necesare pentru apus și răsărit. Introduse de dumneavoastră, niciodată căutate automat.",
    "Less warm to more warm.": "Mai puțin → mai cald.",
    "Install wlsunset or gammastep to change the screen colour.":
        "Instalați wlsunset sau gammastep pentru a schimba culoarea ecranului.",
    "Latitude and longitude must be numbers": "Latitudinea și longitudinea trebuie să fie numere",
    "Night Shift is on": "Night Shift este activat",
    "Night Shift is off": "Night Shift este dezactivat",
    "Apply Night Shift": "Aplică Night Shift",
    "Play alert sound": "Redă sunetul de alertă",
    "Sound effects": "Efecte sonore",
    "Startup, Trash and notification sounds are not wired yet and not listed.":
        "Sunetele de pornire, coș de gunoi și notificări nu sunt încă conectate și nu apar în "
        "listă.",
    "No sound player found (install pipewire-bin or pulseaudio-utils). Settings are saved but "
    "nothing can be played.":
        "Nu s-a găsit niciun player de sunet (instalați pipewire-bin sau pulseaudio-utils). "
        "Setările sunt salvate, dar nu se poate reda nimic.",
    "Desktop Widgets": "Widgeturi desktop",
    "Desktop Widgets…": "Widgeturi desktop…",
    "Configure visibility, positions and weather location.":
        "Configurați vizibilitatea, pozițiile și locația pentru vreme.",
    "Desktop widgets, visibility, and weather location":
        "Widgeturi desktop, vizibilitate și locație pentru vreme",
    "Desktop widgets and weather location": "Widgeturi desktop și locație pentru vreme",
    "Weather location": "Locație pentru vreme",
    "Play sound on login": "Redă un sunet la autentificare",
    "Play sound on logout": "Redă un sunet la deconectare",
    "Play sound for errors": "Redă un sunet la erori",
    "Play sound when emptying Trash": "Redă un sunet la golirea coșului de gunoi",
    "Play sound when connecting a device": "Redă un sunet la conectarea unui dispozitiv",
    "Play sound when removing a device": "Redă un sunet la eliminarea unui dispozitiv",
    "Play a sound when a screenshot is taken": "Redă un sunet la capturarea ecranului",
    "Play feedback when the output volume is changed":
        "Redă un semnal la modificarea volumului de ieșire",
    "Sound effects unavailable: {}": "Efectele sonore nu sunt disponibile: {}",
    "Playing the alert sound": "Se redă sunetul de alertă",
    "Alert volume is 0": "Volumul alertei este 0",
    "No sound player or sound file found": "Nu s-a găsit niciun player sau fișier de sunet",
    "Sound effects saved": "Efectele sonore au fost salvate",
    "System sounds": "Sunete de sistem",
    "System sounds unavailable: {}": "Sunetele de sistem nu sunt disponibile: {}",
    "System sounds saved": "Sunete de sistem salvate",
    "Login, logout, error, notification, emptying the Trash and plugging or removing a drive each "
    "have their own sound in this rice.":
        "Autentificarea, deconectarea, erorile, notificările, golirea coșului de gunoi și "
        "conectarea sau eliminarea unei unități au fiecare un sunet propriu în acest rice.",
    "Login, logout, error, notification, emptying the Recycle Bin and plugging or removing a drive "
    "each have their own sound in this rice.":
        "Autentificarea, deconectarea, erorile, notificările, golirea coșului de reciclare și "
        "conectarea sau eliminarea unei unități au fiecare un sunet propriu în acest rice.",
    "Used by the menus, the taskbar and app shortcuts of this rice.":
        "Folosit de meniurile, bara de activități și comenzile rapide ale aplicațiilor din acest rice.",
    "atomupd-manager (the SteamOS updater) is missing.":
        "atomupd-manager (programul de actualizare SteamOS) lipsește.",
    "Play system sounds": "Redă sunetele de sistem",
    "System sound volume": "Volumul sunetelor de sistem",
    "System sound volume: {}%": "Volumul sunetelor de sistem: {}%",
    "System sound volume is 0": "Volumul sunetelor de sistem este 0",
    "Play sample": "Redă o mostră",
    "Playing the sample sound": "Se redă sunetul de probă",
    "Balance (left to right)": "Balans (stânga–dreapta)",
    "Clock format {}": "Format ceas {}",
    "No matching settings. Try Wi-Fi, Sound, Display or Battery.":
        "Nicio setare potrivită. Încercați Wi-Fi, Sunet, Ecran sau Baterie.",
    "Balance unavailable: {}": "Balansul nu este disponibil: {}",
    "Level meter unavailable: ": "Indicatorul de nivel nu este disponibil: ",
    "Level meter unavailable: {}": "Indicatorul de nivel nu este disponibil: {}",
    "Wallpaper applied": "Fundalul a fost aplicat",
    "Users & Groups": "Utilizatori și grupuri",
    "Account details, groups and password": "Detalii cont, grupuri și parolă",
    "Language & Region": "Limbă și regiune",
    "Display language, formats, time format and first weekday":
        "Limba de afișare, formate, format orar și prima zi a săptămânii",
    "Personal": "Personal",
    "Wallpaper and Light/Dark appearance": "Fundal și aspect luminos/întunecat",
    "Desktop Background": "Fundal desktop",
    "Desktop Icons": "Pictograme desktop",
    "Choose which built-in icons appear on the Meridian desktop.":
        "Alegeți ce pictograme integrate apar pe biroul Meridian.",
    "Files (Documents)": "Fișiere (Documente)",
    "Trash": "Coș de gunoi",
    "Home Folder": "Dosar personal",
    "Pictures": "Imagini",
    "Music": "Muzică",
    "Drives": "Unități",
    "Removable Drives": "Unități amovibile",
    "Desktop icons updated": "Pictogramele desktop au fost actualizate",
    "Desktop icon settings must be a mapping":
        "Setările pictogramelor desktop trebuie să fie o mapare",
    "Unknown desktop icon keys: {}": "Chei necunoscute pentru pictograme desktop: {}",
    "Desktop icon {} must be a boolean": "Pictograma desktop {} trebuie să fie o valoare booleană",
    "Fill Screen": "Umple ecranul",
    "Fit to Screen": "Potrivește la ecran",
    "Stretch to Fill Screen": "Întinde pe tot ecranul",
    "Your pictures": "Imaginile proprii",
    "Own galleries": "Galerii proprii",
    "Add picture folder…": "Adaugă dosar de imagini…",
    "Choose a folder with pictures": "Alegeți un dosar cu imagini",
    "Gallery added. All rices show it.": "Galeria a fost adăugată. Toate rice-urile o afișează.",
    "Remove gallery": "Elimină galeria",
    "The pictures stay in their folder.": "Imaginile rămân în dosarul lor.",
    "Show more": "Arată mai multe",
    "Folder not reachable": "Dosar inaccesibil",
    "Your picture folders": "Dosarele cu imagini",
    "No pictures": "Nicio imagine",
    "1 picture": "1 imagine",
    "{} pictures": "{} imagini",
    "The gallery must be an existing folder": "Galeria trebuie să fie un dosar existent",
    "No more galleries can be added": "Nu mai pot fi adăugate galerii",
    "Loading…": "Se încarcă…",
    "Use Default": "Implicit",
    "Power mode, lid behavior, and display sleep":
        "Mod de alimentare, comportamentul capacului și suspendarea ecranului",
    "Screen lock timeout and lock security":
        "Timp până la blocarea ecranului și securitatea blocării",
    "Trackpad": "Touchpad",
    "Clock, timezone, and automatic time sync": "Ceas, fus orar și sincronizare automată a orei",
    "Dock & Menu Bar": "Dock și bară de meniu",
    "Dock size, edge, magnification, auto-hide, and Hot Corners":
        "Mărimea Dock-ului, margine, mărire, ascundere automată și colțuri active",
    "General · About": "General · Despre",
    "Hardware, operating system, and RiceBowl version":
        "Hardware, sistem de operare și versiunea RiceBowl",
    "Do Not Disturb": "Nu deranja",
    "Silences incoming notification banners through the active RicePop/Mako notification service.":
        "Oprește bannerele notificărilor primite prin serviciul de notificări activ RicePop/Mako.",
    "Refresh Focus state": "Reîmprospătează starea Focus",
    "Light": "Luminos",
    "Dark": "Întunecat",
    "System": "Sistem",
    "Screen Lock": "Blocare ecran",
    "Meridian uses swaylock (ext-session-lock) with a blurred wallpaper and centred avatar.":
        "Meridian folosește swaylock (ext-session-lock) cu fundal estompat și avatar centrat.",
    "Lock Screen Now": "Blochează ecranul acum",
    "Open Battery & Sleep timeouts…": "Deschide timpii pentru baterie și repaus…",
    "Dock": "Dock",
    "Bottom": "Jos",
    "Left": "Stânga",
    "Right": "Dreapta",
    "Disable Magnification": "Dezactivează mărirea",
    "Enable Magnification": "Activează mărirea",
    "Disable Auto-Hide": "Fără ascundere automată",
    "Enable Auto-Hide": "Cu ascundere automată",
    "Hot Corners": "Colțuri active",
    "Reset Hot Corners to Off": "Oprește colțurile active",
    "About This Computer": "Despre acest computer",
    "Computer Name": "Numele computerului",
    "Operating System": "Sistem de operare",
    "Kernel": "Kernel",
    "Processor": "Procesor",
    "Memory": "Memorie",
    "Desktop Session": "Sesiune desktop",
    "Active Rice": "Rice activ",
    "Enter Password": "Introduceți parola",
    "Press Enter to unlock or Esc to clear.":
        "Apăsați Enter pentru deblocare sau Esc pentru ștergere.",
    "Locked": "Blocat",
    "swaylock owns authentication and draws the live input ring.":
        "swaylock gestionează autentificarea și desenează inelul de introducere.",
    "Search System Settings": "Caută în Setări sistem",
    "Dock magnification updated": "Mărirea Dock-ului a fost actualizată",
    "Dock auto-hide updated": "Ascunderea automată a Dock-ului a fost actualizată",
    "Hot Corners reset to off": "Colțuri active oprite",
    "Screen lock requested": "S-a solicitat blocarea ecranului",
    "Current mode: {}": "Mod curent: {}",
    "Appearance set to {}": "Aspect setat la {}",
    "Display sleep timeout: {}s · Idle suspend timeout: {}s":
        "Suspendare ecran după: {}s · Suspendare în inactivitate după: {}s",
    "Lock screen policy unavailable: {}": "Politica de blocare a ecranului nu este disponibilă: {}",
    "Dock position saved: {}": "Poziția Dock-ului salvată: {}",
    "Dock icon size saved: {} px": "Mărimea pictogramelor din Dock salvată: {} px",
    "Position: {} · Icon size: {} px · Magnification: {} · Auto-hide: {}":
        "Poziție: {} · Mărime pictograme: {} px · Mărire: {} · Ascundere automată: {}",
    "Top-left: {} · Top-right: {} · Bottom-left: {} · Bottom-right: {}":
        "Stânga sus: {} · Dreapta sus: {} · Stânga jos: {} · Dreapta jos: {}",
    "Choose either Luna or Meridian settings view":
        "Alegeți vizualizarea setărilor Luna sau Meridian",
    "Not in RiceBowl Wayland session": "Nu sunteți într-o sesiune RiceBowl Wayland",
    "Owner-private RiceBowl config directory is unavailable":
        "Dosarul privat de configurare RiceBowl nu este disponibil",
    "Unsupported Dock position": "Poziție neacceptată pentru Dock",
    "Appearance mode must be system, light, or dark":
        "Modul de aspect trebuie să fie system, light sau dark",
    "Unsupported hot-corner action: {}": "Acțiune neacceptată pentru colțul activ: {}",
    "Meridian Shortcuts": "Scurtături Meridian",
    "Customize shell shortcuts and apply them live to the running Meridian session.":
        "Personalizați scurtăturile interfeței și aplicați-le direct în sesiunea Meridian activă.",
    "Spotlight / App Finder": "Spotlight / Căutare aplicații",
    "RiceBowl Menu": "Meniul RiceBowl",
    "Enterprise Wi-Fi": "Wi-Fi Enterprise",
    "Control Center": "Centru de control",
    "Notification Center": "Centru de notificări",
    "Apply shortcuts": "Aplică scurtăturile",
    "Meridian shortcuts saved and reloaded": "Scurtăturile Meridian au fost salvate și reîncărcate",
    "Invalid shortcut key: {}": "Tastă de scurtătură nevalidă: {}",
    "Display sleep timeout": "Suspendarea ecranului după",
    "Idle suspend timeout": "Suspendare în inactivitate după",
    "Size": "Mărime",
    "Magnification": "Mărire",
    "Position on Screen": "Poziția pe ecran",
    "Automatically hide and show the Dock": "Ascunde și arată automat Dock-ul",
    "Top Left": "Stânga sus",
    "Top Right": "Dreapta sus",
    "Bottom Left": "Stânga jos",
    "Bottom Right": "Dreapta jos",
    "Reset Hot Corners": "Resetează colțurile",
    "Charging": "Se încarcă",
    "Fully charged": "Încărcată complet",
    "Discharging": "Se descarcă",
    "Battery status unknown": "Stare baterie necunoscută",
    "Battery: {} · {}": "Baterie: {} · {}",
    "printing": "imprimă",
    "disabled": "dezactivată",
    "idle": "inactivă",
    "ready": "gata",
    "default": "implicit",
    "signal": "semnal",
    "Open (no password)": "Deschisă (fără parolă)",
    "pair": "asociere",
    "trust": "încredere",
    "connect": "conectare",
    "Bluetooth {} timed out": "Operația Bluetooth „{}” a expirat",
    "bluetoothctl is not installed": "bluetoothctl nu este instalat",
    "labwc is not installed": "labwc nu este instalat",
    "brightnessctl is not installed": "brightnessctl nu este instalat",
    "udisksctl (udisks2) is not installed": "udisksctl (udisks2) nu este instalat",
    "apt-get is not installed": "apt-get nu este instalat",
    "localectl is not installed": "localectl nu este instalat",
    "lpoptions is not installed": "lpoptions nu este instalat",
    "lpstat is not installed": "lpstat nu este instalat",
    "swaylock is not installed; screen cannot be secured":
        "swaylock nu este instalat; ecranul nu poate fi securizat",
    "busctl is not installed; logind is unreachable":
        "busctl nu este instalat; logind nu poate fi contactat",
    "Wi-Fi radio/scan unavailable: ": "Radio/scanare Wi-Fi indisponibilă: ",
    "System timezone inventory is invalid or incomplete":
        "Lista fusurilor orare ale sistemului este nevalidă sau incompletă",
    "Invalid automatic time selection": "Selecție nevalidă pentru ora automată",
    "Automatic time may have changed; outcome unknown; refresh before retrying":
        "Este posibil ca ora automată să se fi schimbat; rezultat necunoscut; reîmprospătați "
        "înainte de a reîncerca",
    "Automatic time may have changed; verification unavailable; refresh":
        "Este posibil ca ora automată să se fi schimbat; verificare indisponibilă; reîmprospătați",
    "Automatic time may have changed; verification failed":
        "Este posibil ca ora automată să se fi schimbat; verificarea a eșuat",
    "Use YYYY-MM-DD HH:MM:SS local time": "Folosiți ora locală în format YYYY-MM-DD HH:MM:SS",
    "Choose a valid local calendar date and time": "Alegeți o dată și o oră locală valide",
    "System clock year is outside the supported range":
        "Anul ceasului de sistem este în afara intervalului acceptat",
    "System time may have changed; outcome unknown; refresh before retrying":
        "Este posibil ca ora sistemului să se fi schimbat; rezultat necunoscut; reîmprospătați "
        "înainte de a reîncerca",
    "System time may have changed; NTP verification unavailable; refresh":
        "Este posibil ca ora sistemului să se fi schimbat; verificarea NTP este indisponibilă; "
        "reîmprospătați",
    "System time may have changed; automatic time was re-enabled; refresh":
        "Este posibil ca ora sistemului să se fi schimbat; ora automată a fost reactivată; "
        "reîmprospătați",
    "System time may have changed; verification failed":
        "Este posibil ca ora sistemului să se fi schimbat; verificarea a eșuat",
    "Choose a timezone from the current system list":
        "Alegeți un fus orar din lista actuală a sistemului",
    "Timezone may have changed; outcome unknown; refresh before retrying":
        "Este posibil ca fusul orar să se fi schimbat; rezultat necunoscut; reîmprospătați "
        "înainte de a reîncerca",
    "Timezone may have changed; verification unavailable; refresh":
        "Este posibil ca fusul orar să se fi schimbat; verificare indisponibilă; reîmprospătați",
    "Timezone may have changed; verification failed":
        "Este posibil ca fusul orar să se fi schimbat; verificarea a eșuat",
    "Unsupported settings page": "Pagină de setări neacceptată",
    "NetworkManager profile request timed out or unavailable; refresh before retrying":
        "Cererea de profil NetworkManager a expirat sau nu este disponibilă; reîmprospătați "
        "înainte de a reîncerca",
    "NetworkManager rejected the profile request; the connection may have changed, refresh before "
    "retrying":
        "NetworkManager a respins cererea de profil; este posibil ca conexiunea să se fi "
        "schimbat, reîmprospătați înainte de a reîncerca",
    "NetworkManager returned invalid profile data":
        "NetworkManager a returnat date de profil nevalide",
    "Malformed NetworkManager escaped profile":
        "Profil NetworkManager cu secvențe escape incorecte",
    "Invalid NetworkManager active profile identity":
        "Identitate nevalidă a profilului NetworkManager activ",
    "Too many NetworkManager profiles": "Prea multe profiluri NetworkManager",
    "Malformed NetworkManager profile inventory":
        "Listă de profiluri NetworkManager incorect formată",
    "Invalid or duplicate NetworkManager profile": "Profil NetworkManager nevalid sau duplicat",
    "Invalid NetworkManager profile label": "Etichetă nevalidă a profilului NetworkManager",
    "Unnamed profile": "Profil fără nume",
    "Select a saved network profile": "Selectați un profil de rețea salvat",
    "Network profile changed; refresh before applying":
        "Profilul de rețea s-a schimbat; reîmprospătați înainte de a aplica",
    "Network profile may have changed; refresh the current state":
        "Este posibil ca profilul de rețea să se fi schimbat; reîmprospătați starea actuală",
    "Network profile may have changed; provider readback unavailable; refresh before retrying":
        "Este posibil ca profilul de rețea să se fi schimbat; citirea de la furnizor este "
        "indisponibilă; reîmprospătați înainte de a reîncerca",
    "Network profile may have changed; provider verification failed; refresh":
        "Este posibil ca profilul de rețea să se fi schimbat; verificarea de la furnizor a eșuat; "
        "reîmprospătați",
    "Network profile identity changed during verification; refresh":
        "Identitatea profilului de rețea s-a schimbat în timpul verificării; reîmprospătați",
    "Wi-Fi radio state is unavailable": "Starea radio Wi-Fi nu este disponibilă",
    "Wi-Fi selection must be explicit": "Selecția Wi-Fi trebuie să fie explicită",
    "Wi-Fi state changed; refresh before applying":
        "Starea Wi-Fi s-a schimbat; reîmprospătați înainte de a aplica",
    "Wi-Fi radio may have changed; outcome unknown; refresh before retrying":
        "Este posibil ca radioul Wi-Fi să se fi schimbat; rezultat necunoscut; reîmprospătați "
        "înainte de a reîncerca",
    "Wi-Fi may have changed; verification unavailable; refresh before retrying":
        "Este posibil ca Wi-Fi să se fi schimbat; verificare indisponibilă; reîmprospătați "
        "înainte de a reîncerca",
    "Wi-Fi may have changed; verification failed":
        "Este posibil ca Wi-Fi să se fi schimbat; verificarea a eșuat",
    "Wi-Fi security scan returned too many access points":
        "Scanarea de securitate Wi-Fi a returnat prea multe puncte de acces",
    "Malformed NetworkManager Wi-Fi security scan":
        "Scanare de securitate Wi-Fi NetworkManager incorect formată",
    "Wi-Fi security changed or conflicting access points share this name; refresh or use the "
    "NetworkManager connection editor":
        "Securitatea Wi-Fi s-a schimbat sau puncte de acces în conflict au același nume; "
        "reîmprospătați sau folosiți editorul de conexiuni NetworkManager",
    "Wi-Fi scan selection must be explicit":
        "Selecția pentru scanarea Wi-Fi trebuie să fie explicită",
    "Wi-Fi scan unavailable; reconnect NetworkManager and refresh":
        "Scanarea Wi-Fi nu este disponibilă; reconectați NetworkManager și reîmprospătați",
    "Select a visible Wi-Fi network": "Selectați o rețea Wi-Fi vizibilă",
    "Wi-Fi network name is invalid": "Numele rețelei Wi-Fi este nevalid",
    "Wi-Fi network changed; scan again before connecting":
        "Rețeaua Wi-Fi s-a schimbat; scanați din nou înainte de conectare",
    "Wi-Fi connection failed; saved credentials may be missing":
        "Conectarea Wi-Fi a eșuat; este posibil să lipsească datele de autentificare salvate",
    "Wi-Fi may have changed; connection could not be verified":
        "Este posibil ca Wi-Fi să se fi schimbat; conexiunea nu a putut fi verificată",
    "Wi-Fi authentication failed; check password or network settings":
        "Autentificarea Wi-Fi a eșuat; verificați parola sau setările rețelei",
    "This network requires an external authentication editor":
        "Această rețea necesită un editor extern de autentificare",
    "BlueZ Bluetooth service is unavailable": "Serviciul Bluetooth BlueZ nu este disponibil",
    "Bluetooth selection must be explicit": "Selecția Bluetooth trebuie să fie explicită",
    "Bluetooth adapter changed; refresh before applying":
        "Adaptorul Bluetooth s-a schimbat; reîmprospătați înainte de a aplica",
    "Bluetooth power may have changed; outcome unknown; refresh":
        "Este posibil ca alimentarea Bluetooth să se fi schimbat; rezultat necunoscut; "
        "reîmprospătați",
    "Bluetooth power may have changed; verification unavailable; refresh":
        "Este posibil ca alimentarea Bluetooth să se fi schimbat; verificare indisponibilă; "
        "reîmprospătați",
    "Bluetooth power state could not be verified":
        "Starea de alimentare Bluetooth nu a putut fi verificată",
    "Bluetooth connection selection must be explicit":
        "Selecția conexiunii Bluetooth trebuie să fie explicită",
    "Bluetooth device changed; refresh before applying":
        "Dispozitivul Bluetooth s-a schimbat; reîmprospătați înainte de a aplica",
    "Pair the device in a Bluetooth manager first":
        "Asociați mai întâi dispozitivul într-un manager Bluetooth",
    "Bluetooth connection may have changed; outcome unknown; refresh":
        "Este posibil ca conexiunea Bluetooth să se fi schimbat; rezultat necunoscut; "
        "reîmprospătați",
    "Bluetooth connection may have changed; verification unavailable; refresh":
        "Este posibil ca conexiunea Bluetooth să se fi schimbat; verificare indisponibilă; "
        "reîmprospătați",
    "Bluetooth connection change could not be verified":
        "Modificarea conexiunii Bluetooth nu a putut fi verificată",
    "Turn Bluetooth on before scanning for devices":
        "Porniți Bluetooth înainte de a căuta dispozitive",
    "Bluetooth scan timed out or failed": "Scanarea Bluetooth a expirat sau a eșuat",
    "Invalid Bluetooth device address": "Adresă de dispozitiv Bluetooth nevalidă",
    "Bluetooth pairing failed; make sure the device is in pairing mode":
        "Asocierea Bluetooth a eșuat; asigurați-vă că dispozitivul este în modul de asociere",
    "Removing Bluetooth device timed out": "Eliminarea dispozitivului Bluetooth a expirat",
    "Could not remove Bluetooth device": "Dispozitivul Bluetooth nu a putut fi eliminat",
    "The power service did not answer in time; nothing was confirmed":
        "Serviciul de alimentare nu a răspuns la timp; nu s-a confirmat nimic",
    "Power service could not complete the request":
        "Serviciul de alimentare nu a putut finaliza cererea",
    "Screen lock failed; nothing was requested":
        "Blocarea ecranului a eșuat; nu s-a solicitat nimic",
    "Screen lock failed; suspend was not requested":
        "Blocarea ecranului a eșuat; suspendarea nu a fost solicitată",
    "Unsupported power action": "Acțiune de alimentare neacceptată",
    "Power actions are disabled in isolated nested previews":
        "Acțiunile de alimentare sunt dezactivate în previzualizările imbricate izolate",
    "Log Off is disabled in isolated nested previews":
        "Deconectarea este dezactivată în previzualizările imbricate izolate",
    "Log Off needs a labwc-managed session": "Deconectarea necesită o sesiune gestionată de labwc",
    "Select a supported power profile": "Selectați un profil de alimentare acceptat",
    "Power profile provider unavailable; refresh":
        "Furnizorul de profiluri de alimentare nu este disponibil; reîmprospătați",
    "Power profile provider unavailable; refresh before applying":
        "Furnizorul de profiluri de alimentare nu este disponibil; reîmprospătați înainte de a "
        "aplica",
    "Battery provider unavailable; refresh":
        "Furnizorul de date despre baterie nu este disponibil; reîmprospătați",
    "Power profile changed; refresh before applying":
        "Profilul de alimentare s-a schimbat; reîmprospătați înainte de a aplica",
    "Power profile is not supported by this device":
        "Profilul de alimentare nu este acceptat de acest dispozitiv",
    "Power profile may have changed; outcome unknown; refresh":
        "Este posibil ca profilul de alimentare să se fi schimbat; rezultat necunoscut; "
        "reîmprospătați",
    "Power profile may have changed; verification unavailable; refresh":
        "Este posibil ca profilul de alimentare să se fi schimbat; verificare indisponibilă; "
        "reîmprospătați",
    "Power profile change could not be verified":
        "Modificarea profilului de alimentare nu a putut fi verificată",
    "Power profile change failed": "Modificarea profilului de alimentare a eșuat",
    "NetworkManager nmcli is unavailable": "nmcli din NetworkManager nu este disponibil",
    "NetworkManager Wi-Fi scan failed or timed out":
        "Scanarea Wi-Fi NetworkManager a eșuat sau a expirat",
    "Wi-Fi scan options must be explicit booleans":
        "Opțiunile de scanare Wi-Fi trebuie să fie valori booleene explicite",
    "Wi-Fi state must be boolean": "Starea Wi-Fi trebuie să fie booleană",
    "Wi-Fi radio request timed out or failed": "Cererea pentru radioul Wi-Fi a expirat sau a eșuat",
    "NetworkManager could not verify the requested Wi-Fi state":
        "NetworkManager nu a putut verifica starea Wi-Fi solicitată",
    "There is no connected Wi-Fi interface": "Nu există nicio interfață Wi-Fi conectată",
    "Wi-Fi disconnect timed out": "Deconectarea Wi-Fi a expirat",
    "NetworkManager could not disconnect Wi-Fi": "NetworkManager nu a putut deconecta Wi-Fi",
    "Wi-Fi connection timed out": "Conectarea Wi-Fi a expirat",
    "Could not join this Wi-Fi network; saved credentials may be missing":
        "Nu s-a putut realiza conectarea la această rețea Wi-Fi; este posibil să lipsească datele "
        "de autentificare salvate",
    "Select a valid Wi-Fi SSID": "Selectați un SSID Wi-Fi valid",
    "Wi-Fi SSID is not valid UTF-8": "SSID-ul Wi-Fi nu este UTF-8 valid",
    "Wi-Fi SSIDs must not exceed 32 bytes":
        "SSID-urile Wi-Fi nu trebuie să depășească 32 de octeți",
    "Wi-Fi password request timed out or failed": "Cererea de parolă Wi-Fi a expirat sau a eșuat",
    "Wi-Fi authentication failed; check the password or use the network editor":
        "Autentificarea Wi-Fi a eșuat; verificați parola sau folosiți editorul de rețea",
    "Brightness must be between 1 and 100 percent":
        "Luminozitatea trebuie să fie între 1 și 100 la sută",
    "Brightness adjustment failed": "Reglarea luminozității a eșuat",
    "Brightness change was not verified; check backlight permissions":
        "Modificarea luminozității nu a fost verificată; verificați permisiunile iluminării de "
        "fundal",
    "Select an installed audio output": "Selectați o ieșire audio instalată",
    "Audio output selection failed": "Selectarea ieșirii audio a eșuat",
    "Audio output could not be verified": "Ieșirea audio nu a putut fi verificată",
    "Microphone volume must be between 0 and 100":
        "Volumul microfonului trebuie să fie între 0 și 100",
    "Microphone level could not be verified": "Nivelul microfonului nu a putut fi verificat",
    "Microphone mute must be boolean":
        "Dezactivarea sunetului microfonului trebuie să fie o valoare booleană",
    "Microphone mute could not be verified":
        "Dezactivarea sunetului microfonului nu a putut fi verificată",
    "Audio volume must be an integer from 0 to 100":
        "Volumul audio trebuie să fie un număr întreg între 0 și 100",
    "Unable to set verified audio volume": "Nu se poate seta un volum audio verificat",
    "Unable to verify mute state": "Nu se poate verifica starea de dezactivare a sunetului",
    "Bluetooth power must be boolean": "Alimentarea Bluetooth trebuie să fie o valoare booleană",
    "Bluetooth radio is hardware-blocked (check the laptop switch)":
        "Radioul Bluetooth este blocat hardware (verificați comutatorul laptopului)",
    "rfkill is not installed; Bluetooth was not turned on":
        "rfkill nu este instalat; Bluetooth nu a fost pornit",
    "Bluetooth radio could not be unblocked": "Radioul Bluetooth nu a putut fi deblocat",
    "Bluetooth adapter did not appear after unblocking":
        "Adaptorul Bluetooth nu a apărut după deblocare",
    "Bluetooth radio is blocked by rfkill; unblock it in system settings":
        "Radioul Bluetooth este blocat de rfkill; deblocați-l din setările sistemului",
    "Bluetooth radio is blocked by rfkill; unblock it in system settings; Bluetooth was not "
    "turned on":
        "Radioul Bluetooth este blocat de rfkill; deblocați-l din setările sistemului; Bluetooth "
        "nu a fost pornit",
    "No Bluetooth adapter accessible through bluetoothctl or system D-Bus":
        "Niciun adaptor Bluetooth accesibil prin bluetoothctl sau D-Bus de sistem",
    "Bluetooth power may have changed; outcome unknown; refresh before retrying":
        "Este posibil ca alimentarea Bluetooth să se fi schimbat; rezultat necunoscut; "
        "reîmprospătați înainte de a reîncerca",
    "Bluetooth power may have changed; verification failed; refresh":
        "Este posibil ca alimentarea Bluetooth să se fi schimbat; verificarea a eșuat; "
        "reîmprospătați",
    "Bluetooth power may have changed; readback unavailable; refresh":
        "Este posibil ca alimentarea Bluetooth să se fi schimbat; citirea stării este "
        "indisponibilă; reîmprospătați",
    "Bluetooth power changed externally; refresh before retrying":
        "Alimentarea Bluetooth a fost modificată din exterior; reîmprospătați înainte de a "
        "reîncerca",
    "Bluetooth power change could not be verified: ":
        "Modificarea alimentării Bluetooth nu a putut fi verificată: ",
    "Connection target must be boolean": "Ținta conexiunii trebuie să fie booleană",
    "Select a valid Bluetooth device address": "Selectați o adresă de dispozitiv Bluetooth validă",
    "Select a valid Bluetooth address": "Selectați o adresă Bluetooth validă",
    "Bluetooth device is not currently known": "Dispozitivul Bluetooth nu este cunoscut momentan",
    "Bluetooth device identity ambiguous; rescan before connecting":
        "Identitate ambiguă a dispozitivului Bluetooth; scanați din nou înainte de conectare",
    "Bluetooth device identity is ambiguous; rescan before pairing":
        "Identitatea dispozitivului Bluetooth este ambiguă; scanați din nou înainte de asociere",
    "Bluetooth device identity changed; rescan before retrying":
        "Identitatea dispozitivului Bluetooth s-a schimbat; scanați din nou înainte de a reîncerca",
    "Pair the device in Bluetooth settings first":
        "Asociați mai întâi dispozitivul din setările Bluetooth",
    "Switch Bluetooth on before connecting devices":
        "Porniți Bluetooth înainte de a conecta dispozitive",
    "Switch Bluetooth on before pairing": "Porniți Bluetooth înainte de asociere",
    "Bluetooth device action could not be verified: ":
        "Acțiunea asupra dispozitivului Bluetooth nu a putut fi verificată: ",
    "Bluetooth connection may have changed; verification failed; refresh":
        "Este posibil ca conexiunea Bluetooth să se fi schimbat; verificarea a eșuat; "
        "reîmprospătați",
    "Bluetooth connection may have changed; readback unavailable; refresh":
        "Este posibil ca conexiunea Bluetooth să se fi schimbat; citirea stării este "
        "indisponibilă; reîmprospătați",
    "Bluetooth connection changed externally; refresh before retrying":
        "Conexiunea Bluetooth a fost modificată din exterior; reîmprospătați înainte de a "
        "reîncerca",
    "Discover the Bluetooth device in system settings first":
        "Descoperiți mai întâi dispozitivul Bluetooth din setările sistemului",
    "BlueZ system D-Bus and bluetoothctl are unavailable":
        "D-Bus de sistem BlueZ și bluetoothctl nu sunt disponibile",
    "Bluetooth pairing timed out; use system Bluetooth settings":
        "Asocierea Bluetooth a expirat; folosiți setările Bluetooth ale sistemului",
    "Pairing needs an agent or passkey; use system Bluetooth settings":
        "Asocierea necesită un agent sau o cheie de acces; folosiți setările Bluetooth ale "
        "sistemului",
    "BlueZ pairing failed; approve any system passkey dialog or use Bluetooth settings":
        "Asocierea BlueZ a eșuat; aprobați eventualul dialog de cheie de acces al sistemului sau "
        "folosiți setările Bluetooth",
    "Bluetooth pairing outcome unknown; refresh devices before retrying":
        "Rezultatul asocierii Bluetooth este necunoscut; reîmprospătați dispozitivele înainte de "
        "a reîncerca",
    "Bluetooth pairing was not verified": "Asocierea Bluetooth nu a fost verificată",
    "Bluetooth discovery finished but its device list is unavailable":
        "Descoperirea Bluetooth s-a încheiat, dar lista dispozitivelor nu este disponibilă",
    "Unexpected energy policy fields": "Câmpuri neașteptate în politica de energie",
    "Unsupported energy policy version": "Versiune neacceptată a politicii de energie",
    "RiceBowl configuration directory is not private":
        "Dosarul de configurare RiceBowl nu este privat",
    "Power button and lid are handled by the system defaults: systemd-inhibit is not installed.":
        "Butonul de pornire și capacul sunt gestionate de setările implicite ale sistemului: "
        "systemd-inhibit nu este instalat.",
    "Screen-off timeout is unavailable: wlopm is not installed.":
        "Oprirea ecranului după un interval nu este disponibilă: wlopm nu este instalat.",
    "Unexpected RiceSpice preference fields": "Câmpuri neașteptate în preferințele RiceSpice",
    "Unsupported RiceSpice preference value": "Valoare neacceptată în preferințele RiceSpice",
    "RiceSpice preferences exceed the size limit":
        "Preferințele RiceSpice depășesc limita de mărime",
    "Unsupported RiceSpice preference version": "Versiune neacceptată a preferințelor RiceSpice",
    "RiceBowl settings directory must not be group-writable":
        "Dosarul de setări RiceBowl nu trebuie să poată fi modificat de grup",
    "Duplicate private RiceBowl settings JSON key":
        "Cheie JSON duplicată în setările private RiceBowl",
    "Cannot read private RiceSpice preferences": "Preferințele private RiceSpice nu pot fi citite",
    "Unsafe RiceSpice preference file": "Fișier de preferințe RiceSpice nesigur",
    "Invalid RiceSpice preference JSON": "JSON nevalid în preferințele RiceSpice",
    "Invalid legacy RiceSpice preference fields":
        "Câmpuri nevalide în preferințele RiceSpice vechi",
    "Invalid RiceSpice preference fields": "Câmpuri nevalide în preferințele RiceSpice",
    "Unsafe RiceSpice preference lock": "Blocare nesigură a preferințelor RiceSpice",
    "Preferences changed elsewhere; refresh before applying":
        "Preferințele au fost modificate în altă parte; reîmprospătați înainte de a aplica",
    "Private labwc rc.xml exceeds maximum size":
        "Fișierul privat rc.xml al labwc depășește mărimea maximă",
    "Private labwc rc.xml is not valid XML": "Fișierul privat rc.xml al labwc nu este XML valid",
    "Unexpected labwc XML document": "Document XML labwc neașteptat",
    "Cannot read the session compositor settings":
        "Setările compozitorului sesiunii nu pot fi citite",
    "Could not apply the input settings": "Setările de intrare nu au putut fi aplicate",
    "RicePop host configuration changed": "Configurația gazdei RicePop s-a schimbat",
    "Untrusted RicePop session configuration":
        "Configurație de sesiune RicePop care nu este de încredere",
    "Unsafe RicePop session configuration": "Configurație de sesiune RicePop nesigură",
    "RicePop changes require an owned RiceBowl Wayland notification host":
        "Modificările RicePop necesită o gazdă de notificări RiceBowl Wayland deținută",
    "Mako controls or D-Bus ownership tools are missing":
        "Lipsesc comenzile Mako sau instrumentele D-Bus de verificare a proprietarului",
    "Mako mode inventory is unavailable": "Lista modurilor Mako nu este disponibilă",
    "Ambiguous Mako mode inventory": "Listă ambiguă a modurilor Mako",
    "Invalid Mako mode inventory": "Listă nevalidă a modurilor Mako",
    "Mako modes are unreachable": "Modurile Mako nu pot fi accesate",
    "Notification owner changed": "Proprietarul notificărilor s-a schimbat",
    "Do Not Disturb expects explicit boolean states":
        "Nu deranja necesită stări booleene explicite",
    "Do Not Disturb changed; refresh before retrying":
        "Starea Nu deranja s-a schimbat; reîmprospătați înainte de a reîncerca",
    "Do Not Disturb verification failed": "Verificarea Nu deranja a eșuat",
    "Do Not Disturb may have changed; outcome unknown; refresh before retrying":
        "Este posibil ca Nu deranja să se fi schimbat; rezultat necunoscut; reîmprospătați "
        "înainte de a reîncerca",
    "Do Not Disturb may have changed; verification unavailable; refresh":
        "Este posibil ca Nu deranja să se fi schimbat; verificare indisponibilă; reîmprospătați",
    "Unverified D-Bus owner": "Proprietar D-Bus neverificat",
    "No notification owner PID": "Niciun PID pentru proprietarul notificărilor",
    "Invalid notification owner command": "Comandă nevalidă a proprietarului notificărilor",
    "Another application owns notifications": "Altă aplicație gestionează notificările",
    "RiceBowl does not own the active Mako notification host":
        "RiceBowl nu deține gazda de notificări Mako activă",
    "RicePop notification host is not owned by this RiceBowl session":
        "Gazda de notificări RicePop nu aparține acestei sesiuni RiceBowl",
    "Wayland notification host is unreachable":
        "Gazda de notificări Wayland nu poate fi contactată",
    "D-Bus notification inventory tools are missing":
        "Lipsesc instrumentele D-Bus pentru inventarul notificărilor",
    "Mako notification inventory is unavailable": "Lista notificărilor Mako nu este disponibilă",
    "Active notification inventory is ambiguous": "Lista notificărilor active este ambiguă",
    "Notification host response is oversized": "Răspunsul gazdei de notificări este prea mare",
    "Notification host returned invalid JSON": "Gazda de notificări a returnat JSON nevalid",
    "Notification list must be an array": "Lista de notificări trebuie să fie un tablou",
    "Unexpected Mako D-Bus response": "Răspuns D-Bus neașteptat de la Mako",
    "Unsupported Mako read operation": "Operație de citire Mako neacceptată",
    "Duplicate notification JSON key": "Cheie JSON duplicată în notificare",
    "Notification entry is invalid": "Intrarea de notificare este nevalidă",
    "Invalid Mako notification entry": "Intrare de notificare Mako nevalidă",
    "Invalid Mako notification property": "Proprietate nevalidă a notificării Mako",
    "Invalid Mako notification urgency": "Urgență nevalidă a notificării Mako",
    "Invalid Mako notification ID": "ID nevalid al notificării Mako",
    "Invalid Mako notification actions": "Acțiuni nevalide ale notificării Mako",
    "Invalid Mako notification text": "Text nevalid al notificării Mako",
    "Notification text is invalid": "Textul notificării este nevalid",
    "Notification actions are invalid": "Acțiunile notificării sunt nevalide",
    "Notification action is invalid": "Acțiunea notificării este nevalidă",
    "RicePop notification host changed while reading the inbox":
        "Gazda de notificări RicePop s-a schimbat în timpul citirii mesajelor",
    "Invalid RicePop inbox selection": "Selecție nevalidă în inboxul RicePop",
    "RicePop notification changed; refresh the inbox":
        "Notificarea RicePop s-a schimbat; reîmprospătați inboxul",
    "Invalid RicePop inbox host identity": "Identitate nevalidă a gazdei inboxului RicePop",
    "RicePop notification host restarted; refresh the inbox":
        "Gazda de notificări RicePop a repornit; reîmprospătați inboxul",
    "Invalid private RicePop selection": "Selecție privată RicePop nevalidă",
    "Invalid private RicePop action list": "Listă privată de acțiuni RicePop nevalidă",
    "Notification ID must be a nonzero uint32":
        "ID-ul notificării trebuie să fie un uint32 diferit de zero",
    "Notification is no longer active": "Notificarea nu mai este activă",
    "RicePop notification actions changed; refresh the inbox":
        "Acțiunile notificării RicePop s-au schimbat; reîmprospătați inboxul",
    "RicePop notification host changed before dismissal":
        "Gazda de notificări RicePop s-a schimbat înainte de închidere",
    "RicePop notification host changed before action":
        "Gazda de notificări RicePop s-a schimbat înainte de acțiune",
    "Notification dismissal was not confirmed; refresh the inbox before retrying":
        "Închiderea notificării nu a fost confirmată; reîmprospătați inboxul înainte de a "
        "reîncerca",
    "Notification dismissal outcome unknown; refresh the inbox before retrying":
        "Rezultatul închiderii notificării este necunoscut; reîmprospătați inboxul înainte de a "
        "reîncerca",
    "Action key is invalid": "Cheia acțiunii este nevalidă",
    "Notification action is no longer available": "Acțiunea notificării nu mai este disponibilă",
    "Notification action was not confirmed; refresh the inbox before retrying":
        "Acțiunea notificării nu a fost confirmată; reîmprospătați inboxul înainte de a reîncerca",
    "Notification action outcome unknown; refresh the inbox before retrying":
        "Rezultatul acțiunii notificării este necunoscut; reîmprospătați inboxul înainte de a "
        "reîncerca",
    "Output volume: {}% · Muted": "Volum ieșire: {}% · Fără sunet",
    "Output volume: {}%": "Volum ieșire: {}%",
    "Microphone volume: {}% · Muted": "Volum microfon: {}% · Fără sunet",
    "Microphone volume: {}%": "Volum microfon: {}%",
    "output volume": "volum de ieșire",
    "microphone volume": "volum microfon",
    "output": "ieșire",
    "microphone": "microfon",
    " Changes apply immediately.": " Modificările se aplică imediat.",
    " Applies on next Phantom login.": " Se aplică la următoarea autentificare în Phantom.",
    "Automatic light/dark wallpaper": "Fundal automat luminos/întunecat",
    "Set default output": "Setează ieșirea implicită",
    "Set default microphone": "Setează microfonul implicit",
    "Set web browser": "Setează browserul web",
    "Set e-mail": "Setează e-mailul",
    "Set file manager": "Setează managerul de fișiere",
    "Set terminal": "Setează terminalul",
    "Set text editor": "Setează editorul de text",
    "Rice, icons, terminal and graphics": "Rice, pictograme, terminal și grafică",
    "Icons, widgets, clock and weather": "Pictograme, widgeturi, ceas și vreme",
    "Power & lock": "Alimentare și blocare",
    "Screen lock, standby and energy profile": "Blocarea ecranului, repaus și profil de energie",
    "partly English": "parțial în engleză",
    "Default Apps": "Aplicații implicite",
    "Web browser, mail, file manager, and terminal":
        "Browser web, e-mail, manager de fișiere și terminal",
    "Desktop Rice": "Rice desktop",
    "Switch now (live)": "Comută acum (direct)",
    "Restore previous live rice": "Restaurează rice-ul anterior",
    "Live rice switching is unavailable outside a running RiceBowl Wayland session.":
        "Schimbarea directă a rice-ului nu este disponibilă în afara unei sesiuni RiceBowl "
        "Wayland active.",
    "Switched live to {}": "Comutat direct la {}",
    "Restored live rice to {}": "Rice-ul direct a fost restaurat la {}",
    "Session interface language": "Limba interfeței sesiunii",
    "Save session language": "Salvează limba sesiunii",
    "Session language saved; applies at next login":
        "Limba sesiunii salvată; se aplică la următoarea autentificare",
    "Automatic (system locale)": "Automat (limba sistemului)",
    "Applies at the next login for this RiceBowl session only; system locale files stay unchanged.":
        "Se aplică de la următoarea autentificare, doar pentru această sesiune RiceBowl; "
        "fișierele de limbă ale sistemului rămân neschimbate.",
    "Default applications": "Aplicații implicite",
    "Live rice switch failed": "Schimbarea live a rice-ului a eșuat",
    "Live rice restore failed": "Restaurarea live a rice-ului a eșuat",
    "Saved": "Salvat",
    "Idle timeouts apply immediately in the live session. Lid and power-button inhibitors apply "
    "from the next RiceBowl login. Locking is also done before every stand by.":
        "Limitele de inactivitate se aplică imediat în sesiunea curentă. Regulile pentru capac și "
        "butonul de pornire se aplică de la următoarea autentificare RiceBowl. Blocarea se face "
        "și înaintea fiecărei suspendări.",
    "Save & apply power options": "Salvează și aplică opțiunile",
    "Graphics & Memory Mode": "Mod grafic și memorie",
    "Compositor renderer": "Randare compozitor",
    "Auto (GPU — smooth, Nvidia & Gaming)": "Auto (GPU — fluid, Nvidia și jocuri)",
    "Low-RAM (CPU pixman — lowest RAM)": "RAM redus (CPU pixman — RAM minim)",
    "Graphics mode saved (applies on next login)":
        "Mod grafic salvat (se aplică la următoarea autentificare)",
    "Modifier Keys": "Taste modificatoare",
    "Caps Lock": "Caps Lock",
    "Ctrl": "Ctrl",
    "Swap Ctrl and Super": "Inversează Ctrl și Super",
    "Modifier keys saved": "Taste modificatoare salvate",
    "Play startup sound on login": "Redă un sunet la autentificare",
    "Play sound when moving items to Trash": "Sunet la mutarea în coșul de gunoi",
    "Play sound for notifications": "Redă un sunet pentru notificări",
    "Show Trash in Dock": "Arată Coșul de gunoi în Dock",
    "Show unpinned running apps": "Arată aplicațiile deschise nefixate",
    "Show indicators for open applications": "Arată indicatori pentru aplicațiile deschise",
    "Dock preferences saved": "Preferințele Dock au fost salvate",
    "Shown on both the login screen and lock screen.":
        "Apare atât pe ecranul de autentificare, cât și pe cel de blocare.",
    "Preset avatars": "Avatare predefinite",
    "Text editor": "Editor de text",
    "PDF reader": "Cititor PDF",
    "Image viewer": "Vizualizator foto",
    "Music player": "Player muzical",
    "Video player": "Player video",
    "Archive manager": "Manager de arhive",
    "Calendar": "Calendar",
    "App shortcuts on Desktop": "Comenzi rapide pe birou",
    "Add application to Desktop": "Adaugă o aplicație pe birou",
    "Add to Desktop": "Adaugă pe birou",
    "Remove from Desktop": "Elimină de pe birou",
    "Added {} to Desktop": "{} a fost adăugat pe birou",
    "Removed {} from Desktop": "{} a fost eliminat de pe birou",
    "Choose a desktop rice to switch immediately (live) or save for your next login.":
        "Alegeți un rice de birou pentru a comuta imediat (live) sau salvați-l pentru următoarea "
        "autentificare.",
    "Switch live to {}": "Comută live la {}",
    "Account picture": "Imaginea contului",
    "Enrolled fingers: ": "Degete înregistrate: ",
    "none": "niciunul",
    "Enroll right index finger…": "Înregistrează arătătorul drept…",
    "Fingerprint enrolled": "Amprentă înregistrată",
    "Remove enrolled fingerprints": "Elimină amprentele înregistrate",
    "Fingerprints removed": "Amprente eliminate",
    "Sounds": "Sunete",
    "Documents and media": "Documente și media",
    "Picture": "Imagine",
    "Default Programs": "Programe implicite",
    "Quick Launch": "Lansare rapidă",
    "Quick Launch programs": "Programe din Lansare rapidă",
    "Add to Quick Launch": "Adaugă la Lansare rapidă",
    "Reset Quick Launch": "Resetează Lansare rapidă",
    "Control Panel…": "Panou de control…",
    "Desktop Icons & Apps…": "Pictograme birou și aplicații…",
    "System desktop icons": "Pictograme de sistem pe birou",
    "Desktop icon preference saved": "Preferința pentru pictograme a fost salvată",
    "My Computer": "Computerul meu",
    "My Documents": "Documentele mele",
    "Recycle Bin": "Coș de reciclare",
    "My Network Places": "Locurile mele din rețea",
    "RiceBowl setup": "Configurare RiceBowl",
    "No polkit authentication agent is installed: administrator prompts (mounting, power, network "
    "settings) cannot be answered. Install lxpolkit or policykit-1-gnome.":
        "Nu este instalat niciun agent de autentificare polkit: solicitările de administrator "
        "(montare, alimentare, setări de rețea) nu pot primi răspuns. Instalați lxpolkit sau "
        "policykit-1-gnome.",
    "The {label} is not installed: {hint}.": "Componenta „{label}” nu este instalată: {hint}.",
    "network applet": "miniaplicație de rețea",
    "Bluetooth applet": "miniaplicație Bluetooth",
    "update notifier": "notificator de actualizări",
    "install network-manager-gnome (nm-applet) for the network tray icon and Wi-Fi passwords":
        "instalați network-manager-gnome (nm-applet) pentru pictograma de rețea din tavă și "
        "parolele Wi-Fi",
    "install blueman for Bluetooth pairing": "instalați blueman pentru asocierea Bluetooth",
    "Removable-drive balloons are unavailable: install {}.":
        "Baloanele pentru unități amovibile nu sunt disponibile: instalați {}.",
    "Low-battery warnings are unavailable: install libglib2.0-bin (gdbus) and libnotify-bin "
    "(notify-send).":
        "Avertismentele de baterie descărcată nu sunt disponibile: instalați libglib2.0-bin "
        "(gdbus) și libnotify-bin (notify-send).",
    "Small text on this screen?": "Text prea mic pe acest ecran?",
    "{name} is a high-density panel. Try a {scale}x scale in Control Panel > Display; it is "
    "reverted unless you confirm.":
        "{name} este un ecran cu densitate mare. Încercați scalarea {scale}x în Panou de control "
        "> Ecran; se anulează dacă nu confirmați.",
    "Battery low": "Baterie descărcată",
    "Save your work and plug in the charger.": "Salvați-vă lucrul și conectați încărcătorul.",
    "Battery critically low": "Nivel critic al bateriei",
    "Plug in the charger now; the computer may shut down soon.":
        "Conectați încărcătorul acum; calculatorul se poate opri în curând.",
    "Battery almost empty": "Baterie aproape goală",
    "The computer is about to stop; save your work.":
        "Calculatorul este pe cale să se oprească; salvați-vă lucrul.",
    "Removable drive detected": "Unitate amovibilă detectată",
    "Removable drive": "Unitate amovibilă",
    "Eject": "Scoate",
    "{label} can now be removed.": "{label} poate fi scos acum.",
    "Open failed: {error}": "Deschidere eșuată: {error}",
    "Eject failed: {error}": "Scoatere eșuată: {error}",
    "Neither gio nor xdg-open is installed": "Nu este instalat nici gio, nici xdg-open",
    "Screenshot saved": "Captură de ecran salvată",
    "Screenshot not saved": "Captura de ecran nu a fost salvată",
    "Screenshot in {seconds} seconds": "Captură de ecran în {seconds} secunde",
    "The screenshot could not be copied to the clipboard.":
        "Captura de ecran nu a putut fi copiată în clipboard.",
    "Folder: {folder}": "Dosar: {folder}",
    "Also copied to the clipboard.": "Copiată și în clipboard.",
    "Not copied to the clipboard (wl-clipboard missing or error).":
        "Necopiată în clipboard (wl-clipboard lipsește sau a apărut o eroare).",
    "A Wayland session and grim are required.": "Sunt necesare o sesiune Wayland și grim.",
    "The screen could not be captured.": "Ecranul nu a putut fi capturat.",
    "Window selection needs slurp (not installed).":
        "Selectarea ferestrei necesită slurp (neinstalat).",
    "The selection was not valid.": "Selecția nu a fost validă.",
    "The Screenshots folder cannot be created.": "Dosarul de capturi de ecran nu poate fi creat.",
    "The capture failed.": "Capturarea a eșuat.",
    "Application launcher": "Lansator de aplicații",
    "Open files and folders": "Deschide fișiere și dosare",
    "No supported program is installed (looked for: {tools}).":
        "Nu este instalat niciun program compatibil (s-a căutat: {tools}).",
    "{program} could not be started.": "{program} nu a putut fi pornit.",
    "Do Not Disturb hides incoming notification banners while retaining RicePop's active and past "
    "alerts.":
        "Nu deranja ascunde bannerele notificărilor noi, păstrând alertele active și anterioare "
        "din RicePop.",
    "This setting is available only when the full RiceBowl Wayland session owns its Mako "
    "notification service.":
        "Această setare este disponibilă numai când sesiunea Wayland RiceBowl completă deține "
        "serviciul său de notificări Mako.",
    "Refresh notification state": "Reîmprospătează starea notificărilor",
    "Show RicePop inbox": "Arată inboxul RicePop",
    "Do Not Disturb: on": "Nu deranja: activat",
    "Do Not Disturb: off": "Nu deranja: dezactivat",
    "Turn on Do Not Disturb": "Activează Nu deranja",
    "Turn off Do Not Disturb": "Dezactivează Nu deranja",
    "RicePop inbox · current session": "Inbox RicePop · sesiunea curentă",
    "Refresh RicePop inbox": "Reîmprospătează inboxul RicePop",
    "Only messages from this verified RiceBowl notification host are shown. They are not saved by "
    "RiceSpice.":
        "Sunt afișate numai mesajele de la acest serviciu de notificări RiceBowl verificat. "
        "RiceSpice nu le salvează.",
    "Showing at most 64 entries per section. Refresh to check for changes.":
        "Se afișează cel mult 64 de intrări pe secțiune. Reîmprospătați pentru a verifica "
        "modificările.",
    "Active notifications": "Notificări active",
    "Previous notifications": "Notificări anterioare",
    "No active notifications.": "Nicio notificare activă.",
    "No notification history.": "Niciun istoric de notificări.",
    "Unknown application": "Aplicație necunoscută",
    "(untitled)": "(fără titlu)",
    "Dismiss": "Închide",
    "{action} notification from {app}: {summary}": "{action} – notificare de la {app}: {summary}",
    "Notification host changed; verifying RicePop owner":
        "Serviciul de notificări s-a schimbat; se verifică proprietarul RicePop",
    "RicePop notification host disconnected. Previous messages were removed. Refresh after "
    "reconnection.":
        "Serviciul de notificări RicePop s-a deconectat. Mesajele anterioare au fost eliminate. "
        "Reîmprospătați după reconectare.",
    "RicePop inbox queued until the current request completes":
        "Inboxul RicePop așteaptă finalizarea cererii curente",
    "Live notification updates unavailable; use Refresh RicePop inbox":
        "Actualizări în timp real indisponibile; folosiți „Reîmprospătează inboxul RicePop”",
    "RicePop banner appearance · next full Wayland login":
        "Aspectul bannerelor RicePop · la următoarea autentificare Wayland completă",
    "These choices never modify XFCE notifications or a running Mako instance. Only the "
    "RiceBowl-owned host reads them at login.":
        "Aceste opțiuni nu modifică niciodată notificările XFCE sau o instanță Mako în execuție. "
        "Doar serviciul propriu RiceBowl le citește la autentificare.",
    "Saved RicePop appearance unavailable: {error}":
        "Aspectul RicePop salvat nu este disponibil: {error}",
    "Notification font": "Fontul notificărilor",
    "Font size": "Dimensiunea fontului",
    "Default banner duration": "Durata implicită a bannerului",
    "Follow application / no default timeout": "După aplicație / fără expirare implicită",
    "{count} seconds": "{count} secunde",
    "Maximum visible banners": "Număr maxim de bannere vizibile",
    "{count} installed TrueType font families available":
        "{count} familii de fonturi TrueType instalate disponibile",
    "Find installed TrueType fonts": "Caută fonturile TrueType instalate",
    "Save RicePop appearance for next login":
        "Salvează aspectul RicePop pentru următoarea autentificare",
    "Launchpad": "Launchpad",
    "Apps": "Aplicații",
    "Downloads": "Descărcări",
    "Status": "Stare",
    "Name": "Nume",
    "Night Shift": "Night Shift",
    "Gold": "Auriu",
    "Mission Control": "Control ferestre",
    "Internet & System": "Internet și sistem",
    "Audio": "Audio",
    "Desktop": "Birou",
    "Internet": "Internet",
    "Balance": "Balans",
    "Text": "Text",
    "Widgets": "Widgeturi",
    "Classic": "Clasic",
    "Position": "Poziție",
    "OK": "OK",
    # Updates, distro package managers & RiceCooker software search.
    "Automatic (recommended)": "Automat (recomandat)",
    "Available updates": "Actualizări disponibile",
    "Check daily without notifying": "Verifică zilnic fără notificare",
    "Check weekly and notify me": "Verifică săptămânal și notifică-mă",
    "Checking for updates…": "Se caută actualizări…",
    "Download and install": "Descarcă și instalează",
    "Install software": "Instalează software",
    "Installed {} ({})": "Instalat {} ({})",
    "No matching packages found.": "Nu s-au găsit pachete potrivite.",
    "No supported package manager (apt, pacman, dnf, zypper, apk, xbps) was found on this system.":
        "Nu s-a găsit niciun manager de pachete acceptat (apt, pacman, dnf, zypper, apk, xbps) pe acest sistem.",
    "Pending patches": "Corecții în așteptare",
    "Restart required": "Repornire necesară",
    "Search failed: {}": "Căutarea a eșuat: {}",
    "Search packages (e.g. htop, gimp)…": "Caută pachete (de ex. htop, gimp)…",
    "Search software": "Caută software",
    "Searching…": "Se caută…",
    "Turn off Automatic Updates": "Dezactivează actualizările automate",
    "Update Now": "Actualizează acum",
    "You're up to date": "Sistemul este la zi",
    "apk is missing.": "apk lipsește.",
    "xbps-install is missing.": "xbps-install lipsește.",
    "xbps-query is missing.": "xbps-query lipsește.",
    "xbps-remove is missing.": "xbps-remove lipsește.",
    "zypper is missing.": "zypper lipsește.",
    "{} result(s)": "{} rezultat(e)",
    # Browser rices.
    "Use rice browser style": "Folosește stilul browserului pentru rice",
    "Styles Firefox and Waterfox to match this rice. Restart the browser after changing.":
        "Stilizează Firefox și Waterfox conform acestui rice. Reporniți browserul după modificare.",
    "Browser style updated (restart browser to apply)":
        "Stilul browserului a fost actualizat (reporniți browserul pentru aplicare)",
    "Browser style restored": "Stilul browserului a fost restaurat",
    "No Firefox or Waterfox profile found": "Nu s-a găsit niciun profil Firefox sau Waterfox",
    # Clock, Color Picker, Font Viewer, RiceShot Annotator.
    "Add a local note for the selected day…": "Adăugați o notă locală pentru ziua selectată…",
    "Date must be YYYY-MM-DD": "Data trebuie să fie în format AAAA-LL-ZZ",
    "Imported events ({}): ": "Evenimente importate ({}): ",
    "Lap": "Tur",
    "RiceBowl Clock": "Ceas RiceBowl",
    "Save note": "Salvează nota",
    "Saved note for {}": "Notă salvată pentru {}",
    "Stopwatch": "Cronometru",
    "Timer finished": "Temporizatorul s-a terminat",
    "Your countdown has reached 00:00.": "Numărătoarea inversă a ajuns la 00:00.",
    "Color pick cancelled.": "Selectarea culorii a fost anulată.",
    "Copied: {}": "Copiat: {}",
    "Copy": "Copiază",
    "Expected P6 PPM output from grim": "Se aștepta ieșire PPM P6 de la grim",
    "Invalid screen coordinate returned by slurp.": "Coordonată de ecran nevalidă returnată de slurp.",
    "Pick from Screen": "Selectează de pe ecran",
    "Color Picker": "Selector de culori",
    "Sample screen colors & copy HEX, RGB, or HSL": "Preia culori de pe ecran și copiază HEX, RGB sau HSL",
    "Low": "Scăzut",
    "Best: {}": "Optim: {}",
    "World time, countdown timer, stopwatch & calendar notes": "Oră globală, temporizator, cronometru și notițe calendar",
    "WORLD CLOCKS": "CEASURI GLOBALE",
    "RECENT COLORS": "CULORI RECENTE",
    "DESKTOP RICE": "STIL DESKTOP",
    "Font Viewer": "Vizualizator de fonturi",
    "Browse installed families and preview typography live": "Răsfoiește familiile instalate și previzualizează live",
    "Rounded translucent dock & bar": "Dock și bară rotunjite, translucide",
    "Sharp flat tiles & Start menu": "Dale plate ascuțite și meniu Start",
    "Classic glossy blue & warm cream": "Albastru lucios clasic și crem cald",
    "High-contrast Noir-Comic style": "Stil Noir-Comic cu contrast ridicat",
    "No saved colors yet — click Pick from Screen.": "Nicio culoare salvată încă — apasă Selectează de pe ecran.",
    "Screenshot saved": "Captură salvată",
    "5s": "5 s",
    "10s": "10 s",
    "AaBbCc 0123 — Quick fox": "AaBbCc 0123 — Vulpea rapidă",
    "Picked and copied {}": "Selectat și copiat: {}",
    "Recent colors": "Culori recente",
    "RiceBowl Color Picker": "Selector de culori RiceBowl",
    "Screen color picking requires both slurp and grim.":
        "Selectarea culorii de pe ecran necesită atât slurp, cât și grim.",
    "Truncated PPM pixel payload": "Date de pixeli PPM trunchiate",
    "Copy family name": "Copiază numele familiei",
    "RiceBowl Font Viewer": "Vizualizator de fonturi RiceBowl",
    "Search fonts…": "Caută fonturi…",
    "Select a font family": "Selectați o familie de fonturi",
    "Size:": "Dimensiune:",
    "Style:": "Stil:",
    "The quick brown fox jumps over the lazy dog. 0123456789 ÄÖÜäöüß":
        "Muzicologă în bej vând whisky și tequila, preț fix. 0123456789 ĂÂÎȘȚăâîșț",
    "Arrow length must be at least 2 pixels": "Lungimea săgeții trebuie să fie de cel puțin 2 pixeli",
    "Black": "Negru",
    "Color": "Culoare",
    "Color:": "Culoare:",
    "Copied to clipboard": "Copiat în clipboard",
    "Highlight": "Evidențiere",
    "Rectangle": "Dreptunghi",
    "Redo": "Refă",
    "Save": "Salvează",
    "Saved: {}": "Salvat: {}",
    "Selection must be at least 4x4 pixels": "Selecția trebuie să fie de cel puțin 4×4 pixeli",
    "Stroke width": "Grosimea liniei",
    "Text annotation cannot be empty": "Adnotarea text nu poate fi goală",
    "White": "Alb",
    "Width:": "Lățime:",
    # RiceClip UI.
    "RiceClip · Clipboard history": "RiceClip · Istoric clipboard",
    "Session-only text history · search visible previews": "Istoric text doar pentru sesiune · caută previzualizările vizibile",
    "Filter clipboard previews": "Filtrează previzualizările clipboard",
    "Search RiceClip history previews": "Caută previzualizări în istoricul RiceClip",
    "Index": "Nr.",
    "Text preview": "Previzualizare text",
    "Length": "Lungime",
    "Copy selected": "Copiază selecția",
    "Restore selected history item to clipboard": "Restaurează elementul selectat în clipboard",
    "Pin selected": "Fixează selecția",
    "Unpin selected": "Anulează fixarea",
    "Pin selected clipboard item": "Fixează elementul selectat din clipboard",
    "Pause recording": "Pune înregistrarea pe pauză",
    "Clear history": "Golește istoricul",
    "Connecting to existing RiceClip watcher…": "Se conectează la serviciul RiceClip activ…",
    "RiceClip status": "Stare RiceClip",
    "RiceClip request failed; use Refresh to retry": "Cererea RiceClip a eșuat; folosiți Actualizare pentru a reîncerca",
    "Paused · Clipboard previews hidden until recording resumes": "În pauză · Previzualizările sunt ascunse până la reluarea înregistrării",
    "{} · No clipboard text saved in this session": "{} · Niciun text salvat în această sesiune",
    "No previews match your search · {} stored in session memory": "Nicio previzualizare nu corespunde căutării · {} în memoria sesiunii",
    "{} · {} {} in volatile session memory · {} pinned": "{} · {} {} în memoria volatilă a sesiunii · {} fixate",
    "Paused": "În pauză",
    "Recording": "Înregistrare",
    "item": "element",
    "items": "elemente",
    # Welcome wizard.
    "Welcome to RiceBowl": "Bun venit în RiceBowl",
    "Choose your language, desktop rice, and default app skins.": "Alegeți limba, rice-ul desktop și temele implicite pentru aplicații.",
    "Skip": "Omite",
    "Apply and finish": "Aplică și finalizează",
    "Language": "Limbă",
    "Unsupported rice: {}": "Rice neacceptat: {}",
    "Unsupported language: {}": "Limbă neacceptată: {}",
    "Meridian (macOS)": "Meridian (macOS)",
    "Cobalt (Windows 10)": "Cobalt (Windows 10)",
    "Luna (Windows XP)": "Luna (Windows XP)",
    "Phantom (Noir-Comic)": "Phantom (Noir-Comic)",
}
