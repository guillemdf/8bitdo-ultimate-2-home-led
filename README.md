# 8BitDo Ultimate 2 Wireless · Home LED 1%

**Experimental · Windows 11 · Python 3.14 · Clear Blue · firmware 1.10**

[English instructions](#english) · [Créditos / Credits](CREDITS.md) · [GPL-3.0-or-later](LICENSE)

Reduce el brillo del botón Home mediante un parche fijo. El 1 % corresponde al ciclo de trabajo PWM. La luminosidad percibida depende del LED. No hay regulador en tiempo real.

> **Riesgo de dejar el mando inutilizable.** La escritura modifica dos sectores de la memoria. Una interrupción puede impedir que arranque. La recuperación física no está probada. Si solo quieres estudiar el parche, usa las pruebas sin USB.

## Compatibilidad y alcance

Solo se ha probado el parche en **un Ultimate 2 Wireless Clear Blue para PC**. El propietario confirmó que Home se veía mucho más tenue por cable y por radio de 2,4 GHz. Se comprobaron los botones estándar de XInput, los sticks y los gatillos en ambas conexiones. La vibración se comprobó antes del parche. El registro de nuevas unidades de esta edición pública se ha probado en simulación. No se ha validado en otros mandos.

Se exige firmware original estable 1.10, edición 4, USB 2DC8:310B revisión 0114, memoria de 512 KiB, arranque conocido y dos bancos originales coincidentes. Quedan fuera Ultimate 2C, Ultimate Bluetooth, otras revisiones y receptores. Si falla una comprobación, detente. Nunca omitas las protecciones para forzar la instalación.

## Uso en Windows

Extrae el proyecto y abre PowerShell en la carpeta que contiene `instalador.py`. Solo usa la biblioteca estándar de Python. El programa de consola está en español. Cierra Ultimate Software y los juegos. Usa alimentación estable y un cable de datos directo al PC. Desconecta el receptor, la base y todos los dispositivos 8BitDo, incluido el mando.

1. Ejecuta `python -B instalador.py copia`. Cuando lo pida, conecta únicamente el mando en XInput y escribe `SOLO CABLE`. Desconecta el extremo del mando y vuelve a conectarlo **solo cuando lo pida**. El programa compara dos lecturas completas y verifica dos copias cifradas.
2. Ejecuta `python -B instalador.py comprobar` para simular la instalación y la vuelta al original en memoria. Es también la acción predeterminada.
3. Ejecuta `python -B instalador.py lectura` para contrastar el mando original por USB con el respaldo. Mantén el mismo puerto y la misma cuenta de Windows.
4. **Escritura opcional**. Solo si aceptas el riesgo y las comprobaciones anteriores terminaron bien, ejecuta `python -B instalador.py instalar`. Exige escribir una frase de autorización. No muevas el cable ni suspendas el equipo. Espera al evento `verificacion_tras_reinicio` antes de desconectar. Si ya está instalado, no lo repitas.
5. Para volver desde el parche al original de esa unidad, `python -B instalador.py restaurar` también escribe en memoria y exige confirmación. Una actualización oficial puede reemplazar el parche y hacer que este procedimiento deje de ser compatible.

**Si falla una escritura**, conserva la conexión y la alimentación. No fuerces el reinicio, no reintentes a ciegas y no borres el archivo pendiente. Conserva el registro local y busca asistencia técnica. La simulación cubre interrupciones entre operaciones completas y no garantiza la recuperación de un borrado o escritura parcial.

Las copias, la vinculación al puerto y los registros están en `%LOCALAPPDATA%\U2W-Home-LED-Public\Copias`. Las dos copias se guardan en el mismo disco y dependen de DPAPI y del perfil de Windows. Conserva la carpeta completa en privado. Nunca publiques volcados, registros ni archivos de esa carpeta. No se incluye firmware de 8BitDo.

## English

This experimental patch dims the Home LED at a fixed 1% PWM duty cycle. Actual light output was not measured. One Clear Blue controller showed a visibly dimmer Home button over USB and 2.4 GHz. Standard XInput controls were checked on both connections. Vibration was tested before patching. The public enrollment workflow and restoration have only been tested in simulation.

> **Writing firmware can brick your controller.** Physical recovery is unverified. Only use the PC Ultimate 2 Wireless Clear Blue with stock stable 1.10, edition 4, USB 2DC8:310B revision 0114, known bootloader and matching original banks. Other models, Bluetooth variants, 2C and receivers are unsupported. Never bypass a failed check.

Use Windows 11 and Python 3.14. No third-party packages are needed. Open PowerShell in the extracted folder. Close games and Ultimate Software. Use stable power. Start with **all** 8BitDo devices unplugged, including the receiver, dock and controller. The prompts are in Spanish.

1. Run `python -B instalador.py copia`. When prompted, connect only the controller directly over USB in XInput mode and type `SOLO CABLE`. At the next prompt unplug the controller end and press Enter. At the following prompt reconnect it, wait a few seconds and press Enter. Two complete reads are compared and two encrypted backups verified.
2. Run `python -B instalador.py comprobar` for an offline simulation, then `python -B instalador.py lectura` for a read-only check of the stock controller. Stop on any error.
3. Optional physical write commands are `python -B instalador.py instalar` to install or `python -B instalador.py restaurar` to restore the original after patching. Each requires typing the displayed confirmation. Keep the same port and Windows account. Avoid sleep and leave the cable connected until `verificacion_tras_reinicio`. Do not repeat the installation.
4. On write failure, keep power and USB connected. Do not force a restart, retry blindly or remove the pending marker. Seek technical assistance. A later vendor update may overwrite the patch and prevent restoration.

Keep the entire private folder `%LOCALAPPDATA%\U2W-Home-LED-Public\Copias` intact. The two backups share one disk and depend on the Windows DPAPI profile. Never upload backups or logs. No vendor firmware is bundled.

## Pruebas sin USB / Offline tests

En Windows, indica la ruta de tu propio DAT oficial 1.10 fuera del proyecto para ejecutar la suite completa. Sin esa variable se omiten las pruebas que requieren firmware.

On Windows, point to your own official 1.10 DAT outside the repository to run all tests. Without this variable, firmware-dependent tests are skipped.

```powershell
$env:U2W_DAT = "D:\Firmware\U2W-1.10.dat"
python -B -m unittest discover -v
```

| SHA-256 | Expected value |
| --- | --- |
| Stock DAT | `968edee528c23d56e2059288f90c109fa5135f060de5b403e72d0b6c50f5eb87` |
| Stock application | `43d8cd222586f8a118d867cb60b0711dee504aed1354d548958d0e985dac30e7` |
| Directo 1% application | `4f6dba7b224906802b6cf1f4c0c1b5434244158b5cd59e42531803e5737e508b` |

The installer selects only `directo.candidato`. The other PWM models are research fixtures. The final application differs in 259 bytes across sectors `0x0F000` and `0x1C000`. The installer verifies the complete flash before reboot and checks the bootloader and bank A again after reconnection.
