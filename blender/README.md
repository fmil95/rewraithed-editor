# Rewraithed in Blender

Two add-ons for Soul Reaver's levels:

* **The viewer** shows any room, in every version of the game that you have, or all of them on one map.
  It never changes a file of the game.
* **The level editor** changes a room and puts it into the game. It never changes your disc.

## Setup (once)

**On Windows, the easy way:** Rewraithed Editor is a portable Blender with both add-ons ready.
Unzip it into the folder with `rewraithed.exe` and start `rewraithed-editor.exe`.
It needs no settings, so skip the rest of this part.

**In your own Blender** (4.2 or newer, tested with 5.3):

1. On this repository's page, press **Code > Download ZIP** and unzip it.
2. In Blender, open *Edit > Preferences > Add-ons*. Click the arrow at the top right, then
   **Install from Disk...**.
3. In the unzipped folder, pick `blender/rewraithed_viewer.py`. Tick the add-on.
   To edit levels too, do the same with `blender/rewraithed_editor.py`.
4. Click the arrow next to an add-on's name and set two folders. Both add-ons share them.

   | setting | what to pick | Windows | Linux |
   |---|---|---|---|
   | **Rewraithed Folder** | the folder that you play Rewraithed from | `C:\Games\Rewraithed` | `/home/you/Games/Rewraithed` |
   | **Rewraithed Editor Folder** | the folder that you unzipped | `C:\Games\rewraithed-editor` | `/home/you/Games/rewraithed-editor` |

The settings then list every disc with a check mark, and say what is still missing.
You never pick a disc. Put your discs here, and the add-ons find them:

```
Rewraithed/
  disc/              the Retail disc image (.bin, .img or .iso)
  proto/
    february/        one folder for each prototype disc, with any name
    april/
    july/
  lost/              the launcher makes this: Load Lost Levels
  uncut/             the game makes this when it starts with -uncut: the restored rooms
  mods/              your edited rooms
```

* Each disc has its own date, so its folder can have any name.
* The viewer reads the prototype discs directly.
* The level editor needs one more step for a prototype: press *Load Earlier Areas* in the launcher.
  It makes a folder with the prototype's date beside yours, for its maps and your edits.
* The viewer finds the Remaster in Steam, and in it the levels of the E3 demo. Set **Remaster Folder** only if you have it elsewhere.
* The level editor needs the game in the Rewraithed Folder: `rewraithed.exe`, or on Linux the Rewraithed AppImage.
  With more than one AppImage, **Play this unit** starts the newest. The viewer does not need the game.

## The viewer

Rewraithed Editor starts in the viewer's own window. In your own Blender, press **N** over the 3D view, click the
**Viewer** tab and press **Viewer Layout**. It makes a workspace *Viewer* beside *Layout*, and changes nothing else:

| where | what |
|---|---|
| left | the room, **Maps**, **Overlays** and **Elements**, or the **Characters** |
| middle | the 3D view, and below it the script, or the timeline of a character |
| right | **Inspector** and **Linked to**. In Compare also **What changed**, for a character its **Animations** |

You do not have to use it: the sidebar's tabs **Viewer**, **Maps** and **Characters** have the same.

1. Open **Maps**.
2. Pick a version of the game at the top.
3. Open an area, for example **Morlock (mrlock)**, and click a room. It opens straight away.
   * The search box finds rooms by name or area: `mrlock`, `Morlock`, `city9`.
   * **Next to** has the rooms behind the doorways, so you can walk through the game room by room.
   * The level editor's unit box gets the same room, if the editor is on the same version.

   ![The Maps tab, with the Morlock area open and mrlock2 of the February prototype](../screenshots/maps.png)

4. Look around, in the **Viewer** tab.
   * **Material / Spectral** switches the realm.
   * **Load Neighbours** adds the nearest rooms.
   * The bar above the 3D view switches the version. **Page Up** and **Page Down** do the same.
     A grey version does not have the room. `=` means the same files as the version before it.

**See what happens in a room.** For example, open `city9`:

1. In the **Viewer** tab, look at **Overlays**. Each colour is one kind of thing: blue is a doorway, red an
   object, yellow a camera path. The eye hides or shows a kind.
2. In **Elements**, click **Event 1**. Lines go from it to everything that its script uses.
   You can also click a name or a mark in the 3D view.
3. **Inspector** has all its values. **Go to** moves the view there. **Isolate** hides everything that it does not use.
4. **Linked to** has a button for each thing. One like *Event 1 in city19* opens that room.
5. The script shows what the event does, line by line. `when` is the condition, `do` is what then happens:

   ```
   when [0]
       valve #0.SWITCHTURNINGON == 1
   do [0]
       event -3.CALL
   ```

   Pick any other thing, like **valve #0**, and Script shows the first event that uses it.

| overlay | what it is |
|---|---|
| Triggers | zones that a script watches, and moments like *Room entered* |
| Climbable walls | walls that Raziel can climb. They show in the material realm |
| Spectral gates | gates that he can pass through. They show in the spectral realm |
| Events and scripts | what happens, and when. An event has no place, so its name is in the middle of what it uses |
| Markers | places that scripts send someone to |
| Plan markers | places that enemies find their way by |
| Moving groups | walls, doors or water that a script moves or hides |
| Light and water effects | faces that flicker or ripple all the time |
| Camera keys | old camera places, off at the start. Only the February version still uses them |

A paler frame, like *Marked floor* or *Marked strip*, has the mark of a wall or a gate, but is of no use to him.
**Inspector** says why. These rules come from the game's code, and nobody has tried each wall in the game.

*object 4584 (not found)* in a script is no error of the viewer: the game's own script names something that is not in
the room.

**See a room's music and light, at any time of the day.** For example, open `cliff1` and look at **Music and Light**:

* The first box has the room's music, its mood, and the flags that choose a piece of it. If scripts change the
  music, their events are there too: click one to select it.
* Tick **Time of Day** and drag **Hour**. The room and its background change as you drag, with all neighbours that
  you have loaded. The game does this only when it starts with `-uncut`, and only in rooms that are open to the sky.
  The others say so. Far walls do not fade into the background here, as they do in the game.
* **Lights** has the three lamps that shine on Raziel, and those for each group of objects. *From south, 45° up* is
  where a lamp stands. South is down when you look **From Above**. The walls have their own light, in their colours.
* **Edit This Room** opens the room in the level editor.

**See the whole map.** Press **Map** in the bar, or **Whole Map** in **Maps**. The rooms appear area by area,
about 400 in 10 seconds, and you can look around meanwhile. **Esc** stops that, and **Load the Rest** goes on.
For one area, open it in **Maps** and press **Show Area**.

* **Click a room**: it turns orange, and the rooms behind its doorways blue. **Click its name**, or press **Level**,
  to open it. **Map** brings you back.
* **Areas** has an eye for each area, for example to see what is below it. Click an area's name to look at it.
* **From Above** looks straight down, with north at the top. It also works for a single room.
* **Save Picture**, the button next to it, saves what you see as a `.png`. It has the game's textures, so do not
  publish it without a thought.
* **A red line** joins two doorways that lead to each other, but do not meet on the map. The game never shows
  both ways around at once, so it does not notice.
* **Not joined to the map** has the rooms that no doorway leads to. They stand on the right of it.

A map takes up to 2 GB of memory. It stays when you open a room, so that you can go back. **Close Map** lets it go.

**See what changed between two versions.** For example, open `mrlock2` and press **Compare** in the bar.
Set **From** to **Apr 99** and **To** to **Jul 99**. Then pick a view:

* **Overlay**: grey is the same, red is gone, green is new. It ignores textures and light.
* **Side by side**: two views that move together.
* **One at a time**: **Page Up** and **Page Down** switch between the two.

**What changed** lists everything that is new, gone, moved or different. Click one to go there. A script shows
its old lines with `-` and its new ones with `+`, also below the 3D view when you click it. A kind that you hid in
**Overlays** is not in the list.

**Look at the characters.** Press **Characters** in the bar, or open the tab **Characters** in the sidebar. It has Raziel,
Kain, the vampires, bosses, humans and spirits of the version that you pick at the top.

* **Click one** to see its model. The two buttons beside the search box switch between portraits and a list. The number
  in the list is how many animations it has.
* **Only in other versions** has those that this version lacks, for example Turel. A click opens the version that has it.
* The bar switches the version, and so do **Page Up** and **Page Down**. The camera stays where it is.
* **Textured**, **Untextured** and **Wireframe** change how the model looks. **Bones** draws its bones over it.
* **Model 1**, **Model 2**: some have more than one model.
* **Its rooms** has every room that loads it. Click one to open it.
* From a room: click an enemy, then **Show Character** in the **Inspector**. **Level** brings you back to the same place.

A character without a common name has the game's own one, like *mraziel*.

**Play its animations.** The panel **Animations** has all of them, with their length. A click plays one.

* **Play**, one key back or forward, and the first and the last key. **Repeat**, **Speed**, and **Stay in Place**: turn that
  off, and the character walks away as far as the animation takes it.
* The time is Blender's own: its play button, its timeline and its keys work too. There is a mark for each key of the
  animation. In *Viewer Layout* the timeline is below the 3D view, in place of the script.
* The enemies' animations have names, like *Walk* or *Attack 2*: the game's data tells when its code plays them. Raziel's are
  only in the code, so they have numbers. *Walk, arms* is for the arms alone.
* **No Animation** at the top of the list is the model with all bones straight.
* Another version of the character goes on with the same animation. A grey one is damaged in that version: hold the mouse
  over it to see why.
* Your scene keeps its own time. Its frame and its preview range come back when you leave the character.

**Compare two versions of a character.** With a character on show, press **Compare** in the bar. It opens two views with one
camera, and **From** and **To** pick the versions. For the room, press **Level** first, then **Compare**.

* Both play the same animation at the same time. The shorter one waits at its last key.
* **What changed** counts the faces, textures, bones and animations that are not the same.
* In the list, a pencil is a changed animation, a minus is only in **From**, and a plus is only in **To**. **Only Changed**
  hides those that are the same.
* A click on another character keeps both versions, if both have it. **Characters** in the bar goes back to one version.

## The level editor

A unit is one room, like `city9`. Open it, change it, and press **Save**.
The next time the game loads the room, it shows your version.

### 1. Open a unit

1. In the workspace *Layout*, press **N** in the 3D view and click the **Rewraithed** tab.
2. Pick a **Game Version**: **Retail**, the **Lost Levels** or a prototype.
   First use the launcher's *Load Lost Levels* or *Load Earlier Areas* to add those two.
3. Pick a unit, here or in the **Maps** tab, and press **Open**. If you edited it before, your version opens.

**Open** discards changes that you did not save.

You get three collections: the terrain in the `material` realm, the same terrain in the `spectral` realm,
and the `objects`. **Material / Spectral** switches the terrain. If the textures disappear, switch the
3D view to *Material Preview*. **Shift+`** flies through the unit.

### 2. Change it

**Terrain, material realm**
* **Shape**: move, add or delete geometry in Edit Mode (**Tab**).
* **Shapes** builds blocks, ramps, stairs, arches and more. Pick one, press **Place Shapes** and click a
  surface. **R** turns it, **Esc** stops.
* **Texture Brush** (**Ctrl+T**) paints textures. Pick one from the list, or **Ctrl+click** a face to
  take its texture. **R** turns it, **Esc** stops.
* **All Textures** has every texture of the game. A unit has room for a limited number of new ones.
* **Light**: paint vertex colours in Vertex Paint mode.
* **Your own picture**: give the faces a material with a PNG.

**Terrain, spectral realm**
* Move vertices and paint colours only. New geometry comes from the material realm: save that first.

**Objects**
* **G** moves an object, **R** turns it, **Shift+D** copies it and **X** deletes it.
* **The object library** has every type in the game. **Shift+right-click** the ground to choose a place.
  Then **double-click** a type to add it.
* An object from another unit keeps its behaviour, but has no patrol route.
* **Snapping** holds objects to a grid or a surface. **Drop to floor** puts them on the ground.

**Music**
* **Theme** is the music of the room. With **None** the music of the room before goes on: the game has no silence.
* **Mood** is how it starts. Enemies and scripts can still change it.
* **Pieces** are special parts of a theme, like the one for a glyph room. The box says when the theme lacks one.
* **Outdoors** does more than music: the sun burns vampires there. With `-uncut` the light also follows the clock.
* A game with `-uncut` has its own version of some Retail rooms, and plays that one. The editor warns you when you
  open or save such a room.

**Lights**
* **Light of** chooses Raziel or a group of objects, in the realm that you see. Each light has three lamps.
* The ball shows where a lamp stands, seen from above. Drag it, or change the height below it. Below 0 the lamp
  shines from below. A black lamp is off.
* **Show Light** shows the objects in grey and Raziel at the 3D cursor, in the light of that realm. Move the cursor
  with **Shift+right-click**. This Raziel is only a preview: he is never saved.
* **Own Light** gives Raziel a light of his own where he has none. **Add Group** makes a new group for objects.
  Both start as a copy, so nothing looks different at first.
* Select an object to change its group. Save a new object first, because it gets its number then.
* Groups cannot be removed: scripts can use their numbers.
* **Copy Raziel's Light...** gives his light to rooms behind the doorways. It writes their files at once, and undo
  does not take that back. Your other changes of those rooms stay.
* The ground gives light too: Raziel and the monsters are darker on dark ground. Paint its vertex colours for that.

**Rules that keep the level loading**
* Do not rename or join objects in the `material` and `spectral` collections.
* Do not leave holes in walls or floors. The game can crash there.
* Do not move the `portal...` objects.

### 3. Play it

* **Save** checks the unit and puts it into the game. It does not write a unit with a new fault. Some units of the
  game have small faults of their own: those stay as they are. **Show log** has the details.
* **Save As...** writes the level file somewhere else, and leaves the game as it is.
* **Play this unit** starts the game there. The unit needs Raziel's start. If it has none, add one from
  the library.
* **Check object memory** warns about too many *kinds* of enemies or objects near each other. The game
  would scramble their textures. More of the same kind is free.
* **Back to the original** deletes your version of the unit.

### Your files

| what | where, in the Rewraithed Folder |
|---|---|
| your edited units and objects | `mods` |
| your edits of a prototype | `proto/<date>/mods` |
| your edits of the Lost Levels | `lost/mods` |
| working files, safe to delete | `editor-work` |

Copy `mods` to keep a backup. Empty it to get the original game back.

### Not possible yet

* New doorways between existing units. The command-line tool
  [`units.py`](../leveldump/README.md) can make them. **New** makes a new unit.
* Patrols and scripts of enemies.
* Objects with their textures. The editor draws each one in one colour.
* Moving or turning a whole unit.
