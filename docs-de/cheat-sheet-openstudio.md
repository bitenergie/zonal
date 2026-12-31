# Spickzettel OpenStudio-Energiemodell

Wie die Objekte eines OpenStudio-Modells zusammenhängen und Werte vererben. Tasten und Blender-Tipps: [Blender-Spickzettel](cheat-sheet.md).

## OpenStudio-Beziehungsdiagramm

Lesen Sie jeden eingerückten Eintrag als Teil des darüberstehenden Eintrags oder als von ihm verwendet. Zonen, Räume und mechanische Systeme münden alle in den **Energieverbrauch**. Der Schwerpunkt liegt auf der Gebäudehülle (äußere Lasten) und der Gebäudenutzung (innere Lasten), nicht auf jedem Objekt.

<div class="zonal-tree" markdown>

- **Thermische Zone**{ .zt .zt-zone } ein oder mehrere Räume
    - **Thermostat**{ .zt } verbindet die Zone mit ihrem **Mechanischen System**{ .zt .zt-hvac } ([HLK-Anlagen](manual/hvac/index.md))
    - **Raum**{ .zt .zt-space } gehört außerdem zu einem **Stockwerk**{ .zt }
        - **Raumtyp**{ .zt .zt-type } innere Lasten, die alle Räume dieses Typs teilen
            - **Personen**{ .zt .zt-load } **Beleuchtung**{ .zt .zt-load } **Elektrogeräte**{ .zt .zt-load } **Gasgeräte**{ .zt .zt-load }
            - **Lüftung**{ .zt .zt-load } **Infiltration**{ .zt .zt-load }
        - **Zusätzliche Lasten**{ .zt .zt-load } nur für diesen Raum, zusätzlich zum Raumtyp: Arbeitsplatzleuchten, zusätzliche Geräte
        - **Geometrie**{ .zt .zt-geo } äußere Lasten
            - **Oberfläche**{ .zt .zt-geo } → **Teiloberfläche**{ .zt .zt-geo }
            - **Verschattungsflächengruppe**{ .zt .zt-geo } **Innentrennwandgruppe**{ .zt .zt-geo }
        - **Tageslichtsteuerung**{ .zt .zt-light } **Beleuchtungsstärkekarte**{ .zt .zt-light } die Steuerung dimmt die Beleuchtung
- **Grundstücks- / Gebäudeverschattungsgruppe**{ .zt .zt-geo } Verschattung, die zu keinem Raum gehört

</div>

Ressourcen werden einmal definiert und mehrfach referenziert:

<div class="zonal-tree" markdown>

- **Lastdefinition**{ .zt .zt-res } z. B. eine Beleuchtungsdefinition
    - **Lastinstanzen**{ .zt .zt-load } in beliebig vielen Raumtypen und Räumen
- **Zeitplan**{ .zt .zt-res }
    - **Innere Lasten**{ .zt .zt-load } wann und wie stark sie in Betrieb sind
- **Material**{ .zt .zt-res }
    - **Konstruktion**{ .zt .zt-res } ein Stapel aus Materialien
        - **Oberflächen**{ .zt .zt-geo } und **Verschattungsgruppen**{ .zt .zt-geo }

</div>

## OpenStudio-Vererbung

Ein leerer Wert wird weiter oben im Modell nachgeschlagen. Beginnen Sie in jeder Spalte beim roten Punkt und folgen Sie den Pfeilen, bis ein Wert gefunden ist. Setzen Sie Standardwerte weit oben für schnelle globale Änderungen und überschreiben Sie einzelne Objekte, wo nötig.

<div class="zonal-inherit">
<table class="zonal-inherit__table">
<thead>
<tr><th></th><th>Stockwerk</th><th>Thermische Zone</th><th>Raumtyp</th><th>Zeitpläne</th><th>Randbedingung</th><th>Konstruktion</th><th>Thermostat</th><th>Innere Lasten</th></tr>
</thead>
<tbody>
<tr><th>Gebäude</th><td></td><td></td><td class="dn"><i class="y t" title="Vererbt, durch Vorlagen gesetzt"></i></td><td class="dn"><i class="y" title="Vererbt"></i></td><td></td><td class="dn"><i class="y t" title="Vererbt, durch Vorlagen gesetzt"></i></td><td></td><td></td></tr>
<tr><th>Stockwerk</th><td></td><td></td><td class="up dn"></td><td class="up dn"><i class="y" title="Vererbt"></i></td><td></td><td class="up dn"><i class="y" title="Vererbt"></i></td><td></td><td></td></tr>
<tr><th>Raumtyp</th><td></td><td></td><td class="up dn"></td><td class="up dn"><i class="y t" title="Vererbt, durch Vorlagen gesetzt"></i></td><td></td><td class="up dn"><i class="y" title="Vererbt"></i></td><td></td><td><i class="r t" title="Wird zuerst nachgeschlagen, durch Vorlagen gesetzt"></i></td></tr>
<tr><th>Raum</th><td><i class="r" title="Wird zuerst nachgeschlagen"></i></td><td><i class="r" title="Wird zuerst nachgeschlagen"></i></td><td class="up"><i class="r" title="Wird zuerst nachgeschlagen"></i></td><td class="up dn"><i class="y" title="Vererbt"></i></td><td></td><td class="up dn elbow-end"><i class="y" title="Vererbt"></i></td><td></td><td><b title="Lasten des Raumtyps und des Raums werden addiert">+</b><i class="r" title="Wird zuerst nachgeschlagen"></i></td></tr>
<tr><th>Innere Lasten</th><td></td><td></td><td></td><td class="up"><i class="r" title="Wird zuerst nachgeschlagen"></i></td><td></td><td class="up dn side"></td><td></td><td></td></tr>
<tr><th>Oberfläche</th><td></td><td></td><td></td><td></td><td><i class="r" title="Wird zuerst nachgeschlagen"></i></td><td class="up side"><i class="r" title="Wird zuerst nachgeschlagen"></i></td><td></td><td></td></tr>
<tr><th>Teiloberfläche</th><td></td><td></td><td></td><td></td><td><i class="n" title="Von der übergeordneten Oberfläche abgeleitet"></i></td><td class="elbow-start"><i class="r" title="Wird zuerst nachgeschlagen"></i></td><td></td><td></td></tr>
<tr><th>Thermische Zone</th><td></td><td></td><td></td><td></td><td></td><td></td><td><i class="r" title="Wird zuerst nachgeschlagen"></i></td><td></td></tr>
</tbody>
</table>
</div>

<div class="zonal-inherit zonal-inherit--legend">
<span><i class="r"></i> Wird zuerst nachgeschlagen; ein Wert hier gewinnt</span>
<span><i class="y"></i> Wird als Nächstes nachgeschlagen, wenn darunter leer</span>
<span><i class="y t"></i> Wo Gebäudetyp-Vorlagen Werte setzen</span>
<span><i class="n"></i> Vom Übergeordneten abgeleitet, nicht setzbar</span>
<span><b>+</b> Lasten werden addiert</span>
</div>

Weitere Informationen finden Sie in der [OpenStudio-SDK-Benutzerdokumentation](https://natlabrockies.github.io/OpenStudio-user-documentation/reference/model_objects/) (englisch).
