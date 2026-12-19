# ChargeUp Balance

Smart och säker laddning av elbilen i Home Assistant, från ChargeUp Sweden.

ChargeUp Balance håller koll på hemmets elmätare och sänker laddströmmen när huset drar mycket el, så att huvudsäkringen inte löser ut. I smart läge laddar bilen de billigaste timmarna, så att den är klar när du behöver den.

Allt sker lokalt i ditt hem. Det behövs inget moln och inget abonnemang.

## Det här kan ChargeUp Balance

- **Lastbalansering:** laddströmmen anpassas hela tiden efter vad huset drar, fas för fas.
- **Smart laddning:** laddar de billigaste timmarna enligt Nord Pool, och laddar alltid de sista timmarna före "Klar senast".
- **Ladda nu:** laddar direkt, men fortfarande inom säkringens gräns.
- **Egen sida i sidomenyn** (Laddning) med status, elpris, statistik och inställningar.
- **Varningar** om elmätaren eller laddaren tappar kontakten.
- **Hittar laddaren igen** om den får en ny adress i nätverket.

## Det här behöver du

- Home Assistant 2026.11 eller senare.
- En elmätare från HomeWizard (P1-mätaren) som är kopplad till Home Assistant.
- En laddare som är kopplad till Home Assistant med Tuya Local.
- Ett GitHub-konto som är kopplat till Marknadsplatsen. Det behövs för att lägga till ChargeUp Balance och Tuya Local från länk.
- Fem tillägg från Marknadsplatsens katalog: Mushroom, Bubble Card, Plotly Graph Card, ApexCharts Card och card-mod. Laddningssidan visar vilka som saknas.

Elpriset hämtas från Nord Pool. Det kopplar ChargeUp Balance in själv.

## Installation

1. Öppna **Marknadsplatsen** och välj **Lägg till från länk**.
2. Klistra in `https://github.com/ChargeUp-Sweden/chargeup-balance` i fältet **GitHub länk** och välj **Lägg till**.
3. Installera ChargeUp Balance och starta om Home Assistant.
4. Lägg till integrationen ChargeUp Balance. Den letar själv upp din laddare, din elmätare och ditt elområde, så oftast räcker det att gå vidare.

Alla inställningar går att ändra senare, och de finns kvar när du uppdaterar.

## Kontakt

ChargeUp Sweden – https://chargeup-sweden.se

© 2026 Pierre Segerö. Alla rättigheter förbehållna.
