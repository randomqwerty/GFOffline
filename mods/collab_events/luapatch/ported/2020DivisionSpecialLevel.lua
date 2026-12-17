-- collaboration/Division/2020DivisionSpecialLevel (the Division event's HK416 / Vector mini-game) for the final
-- client's battle engine. The script the bundle has was written for the old engine: its doll lookup finds no one
-- (the old team holders stay empty), so the joystick, timer and skills did nothing. collab_events.lua runs this
-- copy instead. Changes, following the game's own port of battle/2021summerMiniGame (battle/3030):
--   doll        GetCharacterControllerNewByCode (view) + GetDataByCode (data); reverseSync on, so the data follows
--               where the joystick puts the view
--   skills      characterData:GetSkillByID(group, true) into the skill buttons (mCurChar / mCurSkill)
--   collision   old CheckCollision: Physics.CheckBox(pos, half size, "BattleObstacle" layer); the half size is the
--               collider's world bounds here, and a step out of a box she already overlaps is allowed
--   range       left/right is not clamped: the old engine kept localPosition.x at 0 (the step went into
--               moveOffset), so the old -8..7 clamp only ever limited a step, never where she could go
--   camera      each step left/right is added to BattleDynamicData.friendlyArmyOffset, which the camera follows
--               (the game's own 2021summerMiniGame port does the same); taken back off at the end
--   buttons     the three skills are not manual skills in the tables (is_manual 0) and this engine's button
--               ignores them: a press on one of these buttons casts it (ForceCastSkill), with its table cooldown;
--               their pointer-down is skipped too (this client opens a skill description on a hold, blank here)
--   scouting    BattleDynamicData.infiScoutDistance on while it runs, as the game's own ports do (enemies out of
--               scouting range are hidden in this engine)
--   cover       old ShelterBuffOn (buff 7123 through skill 90108601) has no caller in this engine: the skill is
--               cast each battle frame the doll stands in an obstacle's hide area (7123 lasts 9 frames)
--   timer       old BattleController.CurBattleTime: battle frames counted here
--   position    each step also moves her battle position (BattleCharacterData.SetWorldPos), which the boss aims at
--               and the range line is drawn from
--   life bars   the old engine's character made the Division bars (LoadDivisionLifeBar); this engine's doesn't, so
--               TheDivisionLifeBar follows her and TheDivisionEnemyLifeBar the boss, filled from their HP and
--               shield (shiledValue / shiledMaxValue: the white part)
--   shots       the boss's regular shots never hurt her in this engine: a shot that lands while she is out of
--               cover hurts her by its 2 (UpdateLife + OnHurtEffect); in cover it is blocked
--               (the battle's own bars of the two are hidden); a button casts only when the skill's own
--               cooldown (IsSkillCD) is over; the boss's shots, hit marks, cover and her HP are logged to 60 s
--   end         enemies' managers (BattleDynamicData.enemyTeamHolder) take the killing damage
-- The rest (UI, result panel, ranks) is the original.
local util = require 'xlua.util'
xlua.private_accessible(CS.CommonAudioController)
xlua.private_accessible(CS.CommonController)
xlua.private_accessible(CS.ResManager)
xlua.private_accessible(CS.BattleManualSkillController)
xlua.private_accessible(CS.BattleObstacleController)
xlua.private_accessible(CS.GF.Battle.BattleController)
xlua.private_accessible(CS.GF.Battle.BattleDynamicData)
xlua.private_accessible(CS.GF.Battle.BattleCharacterControllerNew)
xlua.private_accessible(CS.GF.Battle.BattleFieldTeamHolderNew)
xlua.private_accessible(CS.GF.Battle.BattleCharacterData)
xlua.private_accessible(CS.GF.Battle.BattleSkillData)
xlua.private_accessible(CS.GF.Battle.BattleFrameManager)

local character = nil       -- BattleCharacterControllerNew
local characterData = nil   -- BattleCharacterData
local mCurSkill ={}
local maxX = 60
local minX = -60
local maxY = 2.1
local minY = -7.1
--X分量的系数
local speedXPara = 0.02
--Y分量的系数
local speedYPara = 0.02
local isMoving = false
local thisFrameJoyStick = false
local CountTime = true
local buffskillid = 90108601
local isHK416 = false
local winFunctionFlag = false
local WinBuffID = 7124
local SkillBuffID = 712503

local isCountingTime = false
local countdownTimer = 0
local battleFrames = 0
local isWaitForEndAnim = false
local WaitForEndAnimTimer = 0
local EndAnimWaitTime = 5
local isMovingAnim = false
local isMovingForwardAnim =  true
local BattleController
local boss = nil      -- the boss's view, once its life bar is made
local TextCountdown
local TweenplaySkill1On
local TweenplaySkill1Off
local RankSpriteHolder
local ExtraTime = 0
local eachExtra = 25
local obstacleMask = nil
local armyMoved = 0

local function try(fn)
	local ok, e = pcall(fn)
	if not ok and rawget(_G, "GF_MOD_ERROR") ~= nil then
		GF_MOD_ERROR("mini-game Division port", e)
	end
	return ok
end

local function float(fp)
	if type(fp) == "number" then
		return fp
	end
	return fp:AsFloat()
end

-- the doll by its code: the battle's own lookup, else the gun's own code (a skin can change Gun.code)
local function FindDoll(code)
	local view = CS.BattleLuaUtility.GetCharacterControllerNewByCode(code)
	local data = CS.BattleLuaUtility.GetDataByCode(code)
	if view ~= nil and data ~= nil then
		return view, data
	end
	local list = CS.GF.Battle.BattleController.Instance.listFriendlyCharacterControllers
	for i = 0, list.Count - 1 do
		local v = list[i]
		local d = v.data
		if d ~= nil and d.gun ~= nil and d.gun.info ~= nil and d.gun.info.code == code then
			return v, d
		end
	end
	return nil, nil
end

SkillActive = function(active,showCD)

end
InitSkill1 = function(SkillLabel,skill,pos)
	local skillLabelController = SkillLabel:GetComponent(typeof(CS.BattleManualSkillController))
	--注册技能和人物
	skillLabelController.mCurChar = characterData
	skillLabelController.mCurSkill = skill
	local scale = pos == 1 and -1 or 1
	if pos == 1 or pos == 2 then
		try(function()
			skillLabelController.imgBgActive.sprite = skillLabelController.arrSprBg[0]
			skillLabelController.imgBgActive.transform.localScale = CS.UnityEngine.Vector3(scale, 1, 1)
		end)
		try(function()
			skillLabelController.imageBGDisable.sprite = skillLabelController.arrSprBg[0]
			skillLabelController.imageBGDisable.transform.localScale = CS.UnityEngine.Vector3(scale, 1, 1)
		end)
		try(function()
			skillLabelController.imageHintBg.transform.localScale = CS.UnityEngine.Vector3(scale, 1, 1)
		end)
	end
	try(function()
		skillLabelController.imageRank.sprite = skillLabelController.spriteRarity[characterData.gun.info.rank]
	end)
	try(function()
		skillLabelController.imageIcon.enabled = false
		skillLabelController.imageIcon:GetComponent(typeof(CS.UnityEngine.RectTransform)).sizeDelta = CS.UnityEngine.Vector2(120, 120)
		local mask = skillLabelController.imageIcon:GetComponent(typeof(CS.UnityEngine.UI.RectMask2D))
		if mask ~= nil then
			mask.enabled = true
		end
		local pic = CS.CommonController.LoadSmallPic(characterData.gun, skillLabelController.imageIcon.transform, CS.UnityEngine.Vector2.zero)
		if pic ~= nil then
			pic:ShowTuJian(nil, 0.4, 0.6)
			local transPic = pic:GetComponent(typeof(CS.UnityEngine.RectTransform))
			transPic.localScale = CS.UnityEngine.Vector3(0.75, 0.3, 1)
			transPic.anchoredPosition = CS.UnityEngine.Vector2(0, 18)
		end
		skillLabelController.imageIcon.gameObject:SetActive(true)
	end)
	try(function()
		skillLabelController.goSkill2Perf:SetActive(false)
		skillLabelController.animCDDone.gameObject:SetActive(false)
		skillLabelController.animActive.gameObject:SetActive(false)
		skillLabelController.imageHintBg.gameObject:SetActive(false)
	end)
	if skill ~= nil then
		try(function()
			local skillIcon = CS.CommonController.InstantiateSkillIcon(skill.info:GetIconCodeBySkin(characterData.gun.currentSkinId))
			local rectIcon = skillIcon:GetComponent(typeof(CS.UnityEngine.RectTransform))
			rectIcon:SetParent(skillLabelController.objSkill.transform,false)
			rectIcon:SetSiblingIndex(0)
			rectIcon:SetSizeWithCurrentAnchors(CS.UnityEngine.RectTransform.Axis.Horizontal, 100)
			rectIcon:SetSizeWithCurrentAnchors(CS.UnityEngine.RectTransform.Axis.Vertical, 100)
		end)
	end
	try(function()
		skillLabelController:_Active(true, true)
	end)
	RankSpriteHolder = ImgRank:GetComponent(typeof(CS.UGUISpriteHolder))
end

local function GetAxisX(input)
	local t = 1
	if input.value <= 0.05 then t = 0 end
	return CS.UnityEngine.Mathf.Clamp(
		character.transform.localPosition.x - math.sin(input.eulerAngle) * float(characterData.realtimeSpeed) * speedXPara * t,
		minX, maxX)
end
local function GetAxisY(input)
	local t = 1
	if input.value <= 0.05 then t = 0 end
	return CS.UnityEngine.Mathf.Clamp(
		character.transform.localPosition.z + math.cos(input.eulerAngle) * float(characterData.realtimeSpeed) * speedYPara * t,
		minY, maxY)
end

-- old BattleCharacterController.CheckCollision: an obstacle's box at pos, the doll's collider halved
local function CheckCollision(pos)
	if obstacleMask == nil then
		obstacleMask = CS.UnityEngine.LayerMask.GetMask("BattleObstacle")
	end
	local half = character.transform.localScale / 2
	local col = character.battlCollider
	if col ~= nil and col.BoxCollider ~= nil then
		local ok, ext = pcall(function() return col.BoxCollider.bounds.extents end)
		half = ok and ext or col.BoxCollider.size / 2
	end
	return CS.UnityEngine.Physics.CheckBox(pos, half, CS.UnityEngine.Quaternion.identity, obstacleMask)
end

local said = {}
local function Note(key, text)
	if not said[key] and rawget(_G, "GF_MOD_ERROR") ~= nil then
		said[key] = true
		GF_MOD_ERROR("mini-game Division port", text)
	end
end
local function V(v)
	return string.format("(%.2f,%.2f,%.2f)", v.x, v.y, v.z)
end
-- where the doll, the other fighters and the camera are (the camera ran off to the right in a player's run)
local function NoteField(when)
	pcall(function()
		local out = {when .. ": doll local " .. V(character.transform.localPosition) .. " world " .. V(character.transform.position)}
		pcall(function()
			local p = characterData:GetWorldPos()
			out[#out + 1] = string.format("battle pos (%.2f,%.2f,%.2f), HP %.0f/%.0f", float(p.x), float(p.y), float(p.z),
				float(characterData.currentLife), float(characterData.maxLife))
		end)
		local list = BattleController.listFriendlyCharacterControllers
		for i = 0, list.Count - 1 do
			local v = list[i]
			out[#out + 1] = "friend " .. tostring(v.data.gun.info.code) .. " " .. V(v.transform.position)
		end
		-- the boss's summons: the ammo point she steps on for the third skill (summoner 1498) and the mines
		-- (149701 / 149702); a player saw none (2026-12-10)
		pcall(function()
			local enemies = BattleController.listEnemyCharacterControllers
			for i = 0, enemies.Count - 1 do
				local v = enemies[i]
				out[#out + 1] = "enemy " .. tostring(v.gameObject.name) .. " " .. V(v.transform.position)
			end
		end)
		local cam = BattleController.transform:Find("BattleField/CameraPositionDynamic")
		if cam ~= nil then
			out[#out + 1] = "camera " .. V(cam.position)
		end
		Note("field " .. when, table.concat(out, "; "))
	end)
end

JoyStickMove = function(input)
	if character == nil or characterData == nil then
		return
	end
	thisFrameJoyStick = true
	if input.value >= 0.05 then
		if isMovingAnim == false then
			isMovingAnim = true
			if input.eulerAngle >= math.pi then
				isMovingForwardAnim = true
				character:SetMemberAnimation("move", 1)
			else
				isMovingForwardAnim = false
				character:SetMemberAnimation("move", -1)
			end
		end
		if input.eulerAngle < math.pi then
			if isMovingForwardAnim then
				isMovingForwardAnim = false
				character:SetMemberAnimation("move", -1)
			end
		else
			if not isMovingForwardAnim then
				isMovingForwardAnim = true
				character:SetMemberAnimation("move", 1)
			end
		end
	else
		if isMovingAnim then
			isMovingAnim = false
			character:SetMemberAnimation("wait", 1)
		end
	end
	if input.value < 0 or characterData:IsDead() then
		return
	end
	local here = character.transform.localPosition
	local dx = GetAxisX(input) - here.x
	local dz = GetAxisY(input) - here.z
	local world = character.transform.position
	local inside = CheckCollision(world)
	if dx ~= 0 and not inside and CheckCollision(world + CS.UnityEngine.Vector3(dx, 0, 0)) then
		dx = 0
	end
	if dz ~= 0 and not inside and CheckCollision(world + CS.UnityEngine.Vector3(0, 0, dz)) then
		dz = 0
	end
	Note("first move", "first joystick move: at " .. V(here) .. ", in a wall " .. tostring(inside) .. ", step "
		.. string.format("%.3f,%.3f", dx, dz) .. ", speed " .. tostring(float(characterData.realtimeSpeed)))
	character.transform.localPosition = CS.UnityEngine.Vector3(here.x + dx, here.y, here.z + dz)
	-- the battle's own position of her (BattleCharacterData world pos) moves too: the boss aimed at, and the
	-- range line was drawn from, where she started (a player, 2026-12-11)
	if dx ~= 0 or dz ~= 0 then
		local ok, e = pcall(function()
			local FP = CS.TrueSync.FP
			local p = characterData:GetWorldPos()
			p.x = p.x + FP.FromFloat(dx)
			p.z = p.z + FP.FromFloat(dz)
			characterData:SetWorldPos(p)
		end)
		if not ok then
			Note("logic move", "her battle position can't be moved: " .. tostring(e))
		end
	end
	if dx ~= 0 then
		try(function()
			CS.GF.Battle.BattleDynamicData.friendlyArmyOffset = CS.GF.Battle.BattleDynamicData.friendlyArmyOffset + CS.TrueSync.FP.FromFloat(dx)
			armyMoved = armyMoved + dx
		end)
	end
end

JoyStickBegin = function(input)

end

JoyStickEnd = function(input)
	if isMovingAnim and character ~= nil then
		isMovingAnim = false
		character:SetMemberAnimation("wait", 1)
	end
end

TriggerInvincible = function()

end

-- in an obstacle's hide area: the cover marker (buff 7123, from skill 90108601) kept on
local function InCover()
	local list = BattleController.listBattleObstacles
	if list == nil then
		return false
	end
	local pos = character.transform.position
	for i = 0, list.Count - 1 do
		local o = list[i]
		if o ~= nil and o:GetHideArea(pos) then
			return true
		end
	end
	return false
end

-- each battle frame
local WatchShots      -- below
BattleFrame = function()
	if characterData == nil then
		return
	end
	if CountTime and not winFunctionFlag then
		battleFrames = battleFrames + 1
		pcall(WatchShots)
		if battleFrames == 1 or battleFrames == 300 or battleFrames == 1800 then
			NoteField("frame " .. battleFrames)
		end
		if battleFrames % 150 == 0 and battleFrames <= 1800 then
			-- the boss's shots (skill 901095 at 2+ tiers of its timeline 712504; bullet 975203 marks a hit with
			-- 712303 / 712304) against her HP and cover (7123 marker, 712506 crouched): a player saw no damage
			pcall(function()
				local function tier(d, id)
					return d.conditionListSelf:GetTierByID(id)
				end
				local line = string.format("HP %.0f/%.0f, cover here %s, marker %d, crouched %d, hit %d/%d",
					float(characterData.currentLife), float(characterData.maxLife), tostring(InCover()),
					tier(characterData, 7123), tier(characterData, 712506), tier(characterData, 712303), tier(characterData, 712304))
				if boss ~= nil then
					line = line .. string.format(", boss timeline %d, aim mark on her %d", tier(boss.data, 712504), tier(characterData, 712301))
				end
				Note("hits " .. battleFrames, "frame " .. battleFrames .. ": " .. line)
			end)
		end
	end
	if not characterData:IsDead() and InCover() then
		characterData:ForceCastSkill(buffskillid, true)
	end
end

--Awake：初始化数据
Awake = function()
end

-- the skill buttons: press = cast, cooldown from battle_skill_config cd_time (tenths of a second)
local buttons = {}
local SKILL_CD = {[901080] = 45, [901081] = 45, [901082] = 450, [901083] = 45, [901084] = 45}
local function OwnButton(ctrl)
	for _, b in ipairs(buttons) do
		if b.ctrl == ctrl then
			return b
		end
	end
	return nil
end
local function PressButton(b)
	if winFunctionFlag or characterData == nil or b.skill == nil then
		Note("press none", "skill button pressed with no skill (group " .. tostring(b.group) .. ")")
		return
	end
	-- the skill's own cooldown, the one its button shows (a timer of its own here ran past it, a player 2026-12-11)
	local good, cooling = pcall(function() return b.skill:IsSkillCD() end)
	if good then
		if cooling then
			return
		end
	elseif battleFrames < b.ready then
		return
	end
	local id = b.skill.info.id
	local ok, e = pcall(function() characterData:ForceCastSkill(id, true) end)
	Note("press " .. b.group, "skill button " .. b.group .. " cast " .. tostring(id) .. ": " .. (ok and "ok" or tostring(e)))
	if ok then
		b.ready = battleFrames + (SKILL_CD[b.group] or 45) * 3
	end
end
local function HookButtons()
	util.hotfix_ex(CS.BattleManualSkillController, 'OnPointerUp', function(self, eventData)
		local b = OwnButton(self)
		if b == nil then
			return self:OnPointerUp(eventData)
		end
		local ok, e = pcall(PressButton, b)
		if not ok then
			Note("press error", e)
		end
	end)
	util.hotfix_ex(CS.BattleManualSkillController, 'OnPointerDown', function(self, eventData)
		if OwnButton(self) == nil then
			return self:OnPointerDown(eventData)
		end
	end)
end
local function AddButton(label, group, skill)
	local ok = pcall(function()
		buttons[#buttons + 1] = {ctrl = label:GetComponent(typeof(CS.BattleManualSkillController)), group = group,
		                         skill = skill, ready = 0}
	end)
	if not ok or skill == nil then
		Note("skill " .. group, "skill group " .. group .. " not on the doll")
	end
end

-- the Division life bars (header): made once she is found, moved over their fighter each frame
local bars = {}
local function BarOn(path, target, data, offset, own)
	local prefab = CS.ResManager.GetObjectByPath(path)
	if prefab == nil then
		Note("bar " .. path, "life bar " .. path .. " not found")
		return
	end
	local go = CS.UnityEngine.Object.Instantiate(prefab)
	go.transform:SetParent(CS.BattleUIController.Instance.transform:Find('UI'), false)
	go.transform:SetAsFirstSibling()
	if rawget(_G, "GF_UI_LAYER") ~= nil then
		pcall(GF_UI_LAYER, go, "Division life bar", go.transform.parent.gameObject.layer)
	end
	pcall(function()
		local c = go:GetComponent(typeof(CS.BattleUILifeBarController))
		if c ~= nil then
			c.enabled = false
		end
	end)
	local fill, arrange = nil, nil
	pcall(function()
		if own then
			-- her bar is filled through its own UpdateLife (its lifebar image alone didn't show her losses); its
			-- Update, which follows a source this port never sets, is off: the bar is placed here
			arrange = go:GetComponent(typeof(CS.DivisionLifebarArrange))
			arrange.enabled = false
			fill = arrange.lifebar
		end
	end)
	if fill == nil then
		local f = go.transform:Find(own and "LifeBar" or "Life/LifeBar")
		fill = f ~= nil and f:GetComponent(typeof(CS.ExImage)) or nil
	end
	-- the boss's shield, the white part of its bar (Shield_Gai/ShieldBar)
	local shield = nil
	pcall(function()
		local s = go.transform:Find(own and "ShieldBar" or "Shield_Gai/ShieldBar")
		shield = s ~= nil and s:GetComponent(typeof(CS.ExImage)) or nil
	end)
	bars[#bars + 1] = {go = go, target = target, data = data, offset = offset, fill = fill, arrange = arrange,
	                   width = fill ~= nil and fill.transform.localScale.x or 1,
	                   shield = shield, shieldWidth = shield ~= nil and shield.transform.localScale.x or 1}
end
local function FillBar(img, width, share)
	local U = CS.UnityEngine
	if img.type == U.UI.Image.Type.Filled then
		img.fillAmount = share
	else
		local s = img.transform.localScale
		img.transform.localScale = U.Vector3(width * share, s.y, s.z)
	end
end
local function MoveBars()
	if #bars == 0 then
		return
	end
	local U = CS.UnityEngine
	local good, cam = pcall(function() return U.Camera.main end)
	if not good or cam == nil then
		return
	end
	for _, b in ipairs(bars) do
		if b.go ~= nil and not b.go:isNull() and b.target ~= nil and not b.target:isNull() then
			local ok = pcall(function()
				local screen = cam:WorldToScreenPoint(b.target.position)
				local parent = b.go.transform.parent
				local canvas = b.go:GetComponentInParent(typeof(U.Canvas)).rootCanvas
				local uicam = canvas.renderMode ~= U.RenderMode.ScreenSpaceOverlay and canvas.worldCamera or nil
				local hit, pos = U.RectTransformUtility.ScreenPointToLocalPointInRectangle(parent, U.Vector2(screen.x, screen.y), uicam)
				if hit then
					b.go.transform.localPosition = U.Vector3(pos.x + b.offset.x, pos.y + b.offset.y, 0)
				end
				local share = math.max(0, math.min(1, float(b.data.currentLife) / float(b.data.maxLife)))
				if b.arrange ~= nil then
					if b.shown ~= share then
						b.shown = share
						local good = pcall(function() b.arrange:UpdateLife(share) end)
						if not good and b.fill ~= nil then
							FillBar(b.fill, b.width, share)
						end
					end
				elseif b.fill ~= nil then
					FillBar(b.fill, b.width, share)
				end
				if b.shield ~= nil then
					local most = float(b.data.shiledMaxValue)
					local left = most > 0 and math.max(0, math.min(1, float(b.data.shiledValue) / most)) or 0
					FillBar(b.shield, b.shieldWidth, left)
					local holder = b.shield.transform.parent
					local show = left > 0
					if holder.name == "Shield_Gai" then
						if holder.gameObject.activeSelf ~= show then
							holder.gameObject:SetActive(show)
						end
					elseif b.shield.gameObject.activeSelf ~= show then
						b.shield.gameObject:SetActive(show)
					end
				end
			end)
			if not ok then
				Note("bar move", "a life bar can't follow its fighter")
			end
		end
	end
end
-- the battle's own life bars of the two (the game's 2021summerMiniGame port hides its doll's the same way)
local function HideOwnBars()
	for _, b in ipairs(bars) do
		pcall(function()
			local view = b.view
			if view ~= nil and view.lifeBar ~= nil and view.lifeBar.gameObject.activeSelf then
				view.lifeBar.gameObject:SetActive(false)
			end
		end)
	end
end
-- the engine's damage numbers (BattleUIDamageController.ShowDamageText): the first few are logged, and those next
-- to her counted (whether a shot's hurt below gets one)
local numbers = {calls = 0, hooked = false, said = 0}
local function HookNumbers()
	if numbers.hooked then
		return
	end
	numbers.hooked = true
	util.hotfix_ex(CS.BattleUIDamageController, 'ShowDamageText', function(self, pos, damage, crit, miss, absorb, def, ad, immune)
		pcall(function()
			local her = character.transform.position
			if math.abs(pos.x - her.x) < 2.5 and math.abs(pos.z - her.z) < 2.5 then
				numbers.calls = numbers.calls + 1
			end
		end)
		if numbers.said < 6 then
			numbers.said = numbers.said + 1
			pcall(function()
				local her = character.transform.position
				Note("engine number " .. numbers.said, string.format("engine damage number %s at (%.1f,%.1f,%.1f), she is at (%.1f,%.1f,%.1f)",
					tostring(damage), pos.x, pos.y, pos.z, her.x, her.y, her.z))
			end)
		end
		self:ShowDamageText(pos, damage, crit, miss, absorb, def, ad, immune)
	end)
end
local function UnhookNumbers()
	if numbers.hooked then
		pcall(xlua.hotfix, CS.BattleUIDamageController, 'ShowDamageText', nil)
		numbers.hooked = false
	end
end
-- the boss's regular shots (skill 901095: creation 9752, hurt 263103, fix_damage 2, then bullet 975203). In this
-- engine 9752's hurt never reaches her: every shot ended in 975203's "cover hit" 712304 (hurt 263104: given when
-- she lacks 712303, the mark 263103 leaves on a hit), cover or not, and her HP never fell from them (player
-- report, 2026-12-11). So a shot that arrives (712304 comes on) while she is out of cover hurts her here by its
-- fix_damage (UpdateLife, then her view's OnHurtEffect for the flash and number); in cover it stays blocked
local SHOT_DAMAGE = 2
local shot = {last = 0, said = 0}
WatchShots = function()
	local now = characterData.conditionListSelf:GetTierByID(712304)
	local arrived = now > 0 and shot.last == 0
	shot.last = now
	if not arrived then
		return
	end
	local covered = InCover() or characterData.conditionListSelf:GetTierByID(712506) > 0
		or characterData.conditionListSelf:GetTierByID(7123) > 0
	local why = "blocked by cover"
	if not covered then
		-- UpdateLife (as the end's kill does; Hurted wants a real damage source and threw), then her view's
		-- OnHurtEffect for the hit's flash and number
		local before, calls = float(characterData.currentLife), numbers.calls
		local info = CS.GF.Battle.BattleDamageInfo()
		local ok, e = pcall(function()
			characterData:UpdateLife(info, CS.TrueSync.FP.FromFloat(-SHOT_DAMAGE))
		end)
		local shown, e2 = pcall(function()
			character:OnHurtEffect(info, SHOT_DAMAGE, false, false, false, 0, false,
				CS.ArmorDefenseType.__CastFrom(0), CS.ImmuneDefenseType.__CastFrom(0))
		end)
		why = ok and string.format("hit: HP %.0f -> %.0f, number %s", before, float(characterData.currentLife),
			numbers.calls > calls and "shown" or (shown and "not seen yet" or ("failed: " .. tostring(e2))))
			or ("can't hurt her: " .. tostring(e))
	end
	if shot.said < 4 then
		shot.said = shot.said + 1
		Note("shot " .. shot.said, "boss shot " .. shot.said .. ": " .. why)
	end
end
local function MakeBars()
	BarOn("WorldCollide/TheDivision/TheDivisionLifeBar", character.transform, characterData, {x = -110, y = -30}, true)
	if #bars > 0 then
		bars[#bars].view = character
	end
	local enemies = BattleController.listEnemyCharacterControllers
	for i = 0, enemies.Count - 1 do
		local v = enemies[i]
		if string.find(v.gameObject.name, "Boss") then
			local before = #bars
			BarOn("WorldCollide/TheDivision/TheDivisionEnemyLifeBar", v.transform, v.data, {x = 0, y = 170}, false)
			if #bars > before then
				bars[#bars].view = v
				boss = v
			end
		end
	end
	Note("bars", "life bars made: " .. #bars)
end

local function Setup()
	if isHK416 or character ~= nil then
		return true
	end
	character, characterData = FindDoll('HK416Agent')
	isHK416 = character ~= nil
	if character == nil then
		character, characterData = FindDoll('VectorAgent')
	end
	if character == nil then
		return false
	end
	character.reverseSync = true
	CS.GF.Battle.BattleDynamicData.infiScoutDistance = true
	if isHK416 then
		mCurSkill[0] = characterData:GetSkillByID(901083, true)
		mCurSkill[1] = characterData:GetSkillByID(901082, true)
		mCurSkill[2] = characterData:GetSkillByID(901080, true)
	else
		mCurSkill[0] = characterData:GetSkillByID(901084, true)
		mCurSkill[1] = characterData:GetSkillByID(901082, true)
		mCurSkill[2] = characterData:GetSkillByID(901081, true)
	end
	InitSkill1(Skill1,mCurSkill[0],3)
	InitSkill1(Skill2,mCurSkill[1],1)
	InitSkill1(Skill3,mCurSkill[2],2)
	local groups = isHK416 and {901083, 901082, 901080} or {901084, 901082, 901081}
	buttons = {}
	AddButton(Skill1, groups[1], mCurSkill[0])
	AddButton(Skill2, groups[2], mCurSkill[1])
	AddButton(Skill3, groups[3], mCurSkill[2])
	try(HookButtons)
	try(MakeBars)
	try(HookNumbers)
	character:SetMemberAnimation("wait", 1)
	return true
end

--Start: 加载组件
Start = function()
	--禁止人物拖动
	CS.BattleInteractionController.isGuideInteractable = false
	CS.BattleInteractionController.isGuideCanNotScale = false
	CS.BattleInteractionController.isGuideCanNotOffset = false
	CS.GF.Battle.SkillUtils.AutoSkill = false
	BattleController = CS.GF.Battle.BattleController.Instance
	BattleController.resetAutoSkill = true
	BattleController.resetCameraLock = true
	try(function()
		BattleController.transform:Find("BattleField/CameraPositionDynamic/CameraPositionStatic/Main Camera/ShiningDust").gameObject:SetActive(false)
	end)

	--注册相机
	self.transform:SetParent(CS.BattleUIController.Instance.transform:Find('UI'),false)

	CS.BattleLuaUtility.SwitchUIManualPannel(false) -- 关闭手动技能面板
	TextCountdown = TextTimeCount:GetComponent(typeof(CS.ExText))
	JoyStick:GetComponent(typeof(CS.Joystick)).JoystickMoveHandle = JoyStickMove
	JoyStick:GetComponent(typeof(CS.Joystick)).JoystickEndHandle = JoyStickEnd
	JoyStick:GetComponent(typeof(CS.Joystick)).JoystickBeginHandle = JoyStickBegin
	local tweenplays = Skill1:GetComponents(typeof(CS.TweenPlay))
	TweenplaySkill1On = tweenplays[0]
	TweenplaySkill1Off = tweenplays[1]
	TweenplaySkill1Off.EndHandle = Skill1Off
	CS.GF.Battle.BattleFrameManager.Register(BattleFrame)
	if not Setup() and rawget(_G, "GF_MOD_ERROR") ~= nil then
		GF_MOD_ERROR("mini-game Division port", "HK416Agent / VectorAgent not in the fight yet; tried again each frame")
	end
end
Skill1Off = function()
	Skill1:SetActive(false)
end
local skilltween = false
local healthPercent = 0
Update = function()
	if character == nil and not Setup() then
		return
	end
	if not thisFrameJoyStick then
		if isMoving then
			isMoving = false
			character:SetMemberAnimation("wait", 1);
		end
	end
	thisFrameJoyStick = false
	MoveBars()
	HideOwnBars()
	if CheckWin() and not winFunctionFlag then
		winFunctionFlag = true
		GameFinish()
	end
	if CountTime then
		countdownTimer = battleFrames / 30
		TextCountdown.text = string.format("%.2f",(countdownTimer))
	end
	if characterData.conditionListSelf:GetTierByID(SkillBuffID) > 0 then
		-- picked up a grenade on the field (creation 976101/976103 gives 712501, passive 901094 turns it into 712503)
		Note("grenade", "grenade picked up: the third skill button shows")
		Skill1:SetActive(true)
		skilltween = false
	else
		if not skilltween then
			skilltween = true
			TweenplaySkill1Off:DoTween()
		end
	end
	local t = healthPercent
	healthPercent = float(characterData.currentLife) / float(characterData.maxLife)
	if healthPercent <= 1/3 and t > 1/3 then
		GoExtraTime:SetActive(true)
		TextExtraTime:SetActive(false)
		TextExtraTime:SetActive(true)
		ExtraTime = 2 * eachExtra
		TextExtraTime:GetComponent(typeof(CS.ExText)).text = "+"..ExtraTime.."s"
	else
		if healthPercent <= 2/3 and t > 2/3 then
			GoExtraTime:SetActive(true)
			TextExtraTime:SetActive(false)
			TextExtraTime:SetActive(true)
			ExtraTime = 1 * eachExtra
			TextExtraTime:GetComponent(typeof(CS.ExText)).text = "+"..ExtraTime.."s"
		end
	end
	if isWaitForEndAnim then
		WaitForEndAnimTimer = WaitForEndAnimTimer + CS.UnityEngine.Time.deltaTime
	end
end
function CheckWin()
	return characterData.conditionListSelf:GetTierByID(WinBuffID) > 0
end
function GameFinish()
	isCountingTime = false
	CountTime = false
	isWaitForEndAnim = true
	CS.BattleFrameManager.StopTime(true,99999)
	--showPanel
	ShowResult()
end
function EndGame()
	if WaitForEndAnimTimer >= EndAnimWaitTime then
		CS.BattleFrameManager.ResumeTime()
		local enemies = CS.GF.Battle.BattleDynamicData.enemyTeamHolder.listCharacter
		for i=0,enemies.Count-1 do
			enemies[i]:UpdateLife(CS.GF.Battle.BattleDamageInfo(), -999999)
		end
		ResultGO:SetActive(false)
		CS.UnityEngine.Object.Destroy(self.gameObject)
	end
end
function ShowResult()
	self.gameObject:GetComponent(typeof(CS.UnityEngine.RectTransform)).anchoredPosition = CS.UnityEngine.Vector2(0,0)
	ResultGO:SetActive(true)
	BtnClose:GetComponent(typeof(CS.ExButton)).onClick:AddListener(function()
			EndGame()			
		end)
	if CS.GameData.userInfo ~= nil then
		TextResultName:GetComponent(typeof(CS.ExText)).text = CS.GameData.userInfo.name
		TextResultID:GetComponent(typeof(CS.ExText)).text ="UID:"..CS.GameData.userInfo.userId
	end
	countdownTimer = countdownTimer + ExtraTime
	local countdownMinute = math.modf(countdownTimer / 60)
	local countdownSec = math.modf(countdownTimer - countdownMinute * 60) 
	TextTime:GetComponent(typeof(CS.ExText)).text = string.format("%02d",(countdownMinute))..":"..string.format("%02d",(countdownSec))
	TextTimeShadow:GetComponent(typeof(CS.ExText)).text = "00:" .. TextTime:GetComponent(typeof(CS.ExText)).text
	if isHK416 then
		ResultInfo1:SetActive(true)
		ResultInfo2:SetActive(false)
		ImgResultCharacter1:SetActive(true)
		ImgResultCharacter2:SetActive(false)
	else
		ResultInfo1:SetActive(false)
		ResultInfo2:SetActive(true)
		ImgResultCharacter1:SetActive(false)
		ImgResultCharacter2:SetActive(true)
	end
	if countdownTimer <= 90 then
		ImgRank:GetComponent(typeof(CS.ExImage)).sprite = RankSpriteHolder.listSprite[3]
		ImgRankBright:GetComponent(typeof(CS.ExImage)).sprite = RankSpriteHolder.listSprite[3]
	else
		if countdownTimer <= 120 then
			ImgRank:GetComponent(typeof(CS.ExImage)).sprite = RankSpriteHolder.listSprite[2]
			ImgRankBright:GetComponent(typeof(CS.ExImage)).sprite = RankSpriteHolder.listSprite[2]
		else
			if countdownTimer <= 150 then
				ImgRank:GetComponent(typeof(CS.ExImage)).sprite = RankSpriteHolder.listSprite[1]
				ImgRankBright:GetComponent(typeof(CS.ExImage)).sprite = RankSpriteHolder.listSprite[1]
			else
				ImgRank:GetComponent(typeof(CS.ExImage)).sprite = RankSpriteHolder.listSprite[0]
				ImgRankBright:GetComponent(typeof(CS.ExImage)).sprite = RankSpriteHolder.listSprite[0]
			end
		end
	end
	--CS.GF.Battle.BattleController.Instance.statistics:SetData(CS.GF.Battle.BattleStatistics.true_time, math.floor(countdownTimer * 30))
end
--depose
OnDestroy =function()
	UnhookNumbers()
	for _, b in ipairs(bars) do
		pcall(function() CS.UnityEngine.Object.Destroy(b.go) end)
	end
	bars = {}
	if BattleFrame ~= nil then
		pcall(CS.GF.Battle.BattleFrameManager.DeRegister, BattleFrame)
	end
	if character ~= nil then
		pcall(function() character.reverseSync = false end)
	end
	pcall(function() CS.GF.Battle.BattleDynamicData.infiScoutDistance = false end)
	if armyMoved ~= 0 then
		pcall(function()
			CS.GF.Battle.BattleDynamicData.friendlyArmyOffset = CS.GF.Battle.BattleDynamicData.friendlyArmyOffset - CS.TrueSync.FP.FromFloat(armyMoved)
		end)
		armyMoved = 0
	end
	if #buttons > 0 then
		pcall(xlua.hotfix, CS.BattleManualSkillController, 'OnPointerUp', nil)
		pcall(xlua.hotfix, CS.BattleManualSkillController, 'OnPointerDown', nil)
	end
	buttons = {}
	character = nil
	characterData = nil
	mCurSkill ={}
end
GetTimeFormat = function(value)
	local value2 = math.floor((value - math.floor(value)) * 10)
	local t = string.format("<size=90>%02d</size>:%01d",math.floor(value),value2)
	return t
end
