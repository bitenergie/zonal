# Zeitpläne

!!! reference "Referenz"

    Panel
    :   Seitenleiste ‣ Zonal ‣ OpenStudio-Inspektor ‣ Eigenschaften (Typ *Schedule*)

Ein Zeitplan ist ein konstanter **Wert**, optional verfeinert durch Zeittabellen und Regeln.

## Vorlagen-Zeitpläne

Zeitpläne einer Vorlage werden schreibgeschützt angezeigt und unverändert exportiert. Nur der Wert einer Vorlagenkonstante kann
bearbeitet werden.

Duplizieren und bearbeiten
:   Eine bearbeitbare Kopie erstellen. Objekte, die das Original verwenden, behalten es, weisen Sie die Kopie also dort zu, wo Sie sie wollen.

## Tagesprofile

Zeittabelle für den Standardtag verwenden
:   Den konstanten Wert durch eine Tabelle mit den Zeilen *Bis (h)* und *Wert* ersetzen.

Sommer-Auslegungstag, Winter-Auslegungstag
:   Eine Zeittabelle für den Auslegungstag hinzufügen.

## Regeln

Eine Liste in Prioritätsreihenfolge: die oberste Regel gewinnt. Regeln fügen Sie mit den Schaltflächen neben der Liste hinzu, entfernen und verschieben sie.

Stunden, Wert
:   Der Wert zwischen zwei Stunden des Tages.

Außerhalb
:   Wert außerhalb dieses Bereichs. Aus: der Standardwert des Zeitplans.

Zeittabelle verwenden
:   Der Regel statt eines Stundenbereichs eine vollständige Tagestabelle geben.

## Wann eine Regel gilt

Wochentage
:   Schalter für Wochentage, mit den Kürzeln *Mo-Fr* und *Sa-So*.

Monate
:   Kontrollkästchen für Monate.

Tage des Monats
:   Ein Tagesraster; klicken oder über Tage ziehen.

Daten des Jahres
:   Ein Monatskalender, der die wirksamen Daten des obigen Musters zeigt. Klicken Sie auf einen Tag, um ihn hinzuzufügen oder zu entfernen, oder auf eine Wochen-
    nummer (`w#`), um die Woche umzuschalten. *Zurücksetzen* kehrt zum Muster zurück. Die Wochentage folgen dem Jahr 2009.
