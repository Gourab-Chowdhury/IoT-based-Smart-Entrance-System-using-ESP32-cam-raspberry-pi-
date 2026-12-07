# Smart Entrance — User Manual (for guards and admins)

## Starting the system each day
1. Make sure the server computer is ON and the ESP32-CAM at the gate has power (its red light blinks when it takes a photo).
2. Open a browser and go to the address your IT person gave you, e.g. `http://192.168.1.50:8000/guard`.
3. Log in with your username and password. (Guards: **/guard**. Admin: **/admin**.)
Normally the server starts by itself when the computer boots.

## Security Guard
Keep the **Guard page** open all day. A beep sounds when a vehicle arrives.

Each waiting vehicle shows photos plus:
- **Face** – name of the person recognised ("Unknown" = not registered)
- **Plate read** – number the camera read
- **Plate owner in DB** – who the plate is registered to
- A coloured badge:
  - 🟢 **MATCHED** – the person is the registered owner of that vehicle
  - 🔴 **MISMATCH** – unknown face, unknown plate, or the plate belongs to someone else (the reason is written next to it)
  - 🟠 **WAITING** – only the face or only the plate has been seen so far; wait a few seconds or ask the driver to move closer

Press **ALLOW** to open the gate or **DENY** to keep it closed. You make the final decision, even if the badge is green or red. If unsure, check the driver's ID by speaking to them.
The gate opens within about 1 second of pressing ALLOW. If nobody decides within 90 seconds the gate stays closed and the driver must press the button again.

## Admin
Open the **Admin page**. The top shows today's totals.

**Persons tab**
- *Add a person:* type name → type plate number(s), separated by commas (spaces and dashes don't matter) → choose ONE clear, front-facing photo → **Save**. If it says "No face found", use a better photo.
- *Add another vehicle:* click **+ plate** on the person's row.
- *Delete a person:* click **Delete**. This removes their name, face photo and all their vehicles permanently.

**Vehicles tab** – list of all registered plates and owners; delete a single vehicle here.

**Entry log tab** – every arrival with time, face, plate, match result, decision and who decided. Use it for security audits.

## Common questions
| Question | Answer |
|---|---|
| Person has a new car | Persons tab → **+ plate** |
| Person left the company | Persons tab → **Delete** |
| Face keeps showing "Unknown" | Delete and re-add with a newer, brighter photo |
| Plate read wrongly | Clean the camera lens; ask the driver to stop closer; tell IT to improve lighting |
| Page asks for login again | Normal after closing the browser; enter the same password |
| Nothing appears when a car arrives | Check the ESP32-CAM has power and WiFi; ask IT to check the server |

## Rules
Never share passwords. Admin password only for admins. Do not leave the dashboards open on an unattended screen.
