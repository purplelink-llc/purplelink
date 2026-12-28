extends SceneTree
## Which generated battles break cover? Same staging and dice as RubbleFront's tools/trailer_probe.gd --what=gen, plus what each shot did to
## the target's cover. Lives here so the picker can change without a game release. Run it from the game folder:
##   Godot --headless --path game -s <this file> -- --seeds=N,M,... --vfrom=A --vto=B
## Give several seeds: one seed deals the same few dice to every variant, so a lucky seed shows no misses at all.
## Prints one "GEN {json}" line per variant. "broke" on a shot means the target's cover was standing before it and rubble after.

const Stage := preload("res://tools/trailer_stage.gd")


func _init() -> void:
	var seeds: PackedStringArray = ["1"]
	var va := 1
	var vb := 20
	for arg in OS.get_cmdline_user_args():
		if arg.begins_with("--seeds="):
			seeds = arg.substr(8).split(",")
		elif arg.begins_with("--vfrom="):
			va = int(arg.substr(8))
		elif arg.begins_with("--vto="):
			vb = int(arg.substr(6))
	for sd in seeds:
		for v in range(va, vb + 1):
			_variant(v, int(sd))
	quit()


func _variant(v: int, sd: int) -> void:
	var name := "x%d" % v
	var session := BattleSession.create(Stage.spec_for(name, sd), [], "")
	if session == null:
		return
	var info := Stage.setup(name, session.S)
	var hits := 0
	var refused := 0
	var shots: Array = []
	for st in info["steps"]:
		var res := session.apply(["attack", st["u"], st["tile"], st["foe"]])
		if not res["ok"]:
			refused += 1
			continue
		var shot := {}
		for ev in res.get("events", []):
			if ev["t"] == "attack" and shot.is_empty():
				shot = {"foe": st["foe"], "chance": ev["chance"], "hit": ev["hit"], "crit": ev["crit"], "killed": ev["killed"], "broke": false}
			elif ev["t"] == "cover" and not shot.is_empty() and ev["state"] == "rubble" and ev["from"] != "rubble":
				shot["broke"] = true
		if shot.is_empty():
			continue
		shots.append(shot)
		if shot["hit"]:
			hits += 1
	print("GEN ", JSON.stringify({"v": v, "seed": sd, "ok": refused == 0 and hits > 0, "hits": hits, "refused": refused, "shots": shots, "plan": info["plan"]}))
