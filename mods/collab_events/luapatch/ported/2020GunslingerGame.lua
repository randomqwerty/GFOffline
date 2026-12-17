-- collaboration/GunslingerGirl/2020GunslingerGame (the Gunslinger Girl event's Rico shooting game) for the final
-- client's battle engine; collab_events.lua runs this copy instead of the bundle's, which was written for the old
-- engine (its doll lookup finds no one here, and BattleController.isTheaterPerform is gone). Changes, as in the
-- Division port:
--   doll      GetCharacterControllerNewByCode (view) + GetDataByCode (data); reverseSync on, so the data follows
--             where the joystick puts the view
--   skill     characterData:GetSkillByID(group, true) into the skill button (mCurChar / mCurSkill)
--   no drag   BattleInteractionController's guide locks, for the old isTheaterPerform
--   scouting  BattleDynamicData.infiScoutDistance on while it runs, as the game's own ports do: the targets were
--             out of scouting range and hidden (player report, 2026-12-10)
-- The rest (vertical-only movement, timer stopped by buff 4231) is the original.
local util = require 'xlua.util'
xlua.private_accessible(CS.CommonAudioController)
xlua.private_accessible(CS.CommonController)
xlua.private_accessible(CS.ResManager)
xlua.private_accessible(CS.BattleManualSkillController)
xlua.private_accessible(CS.GF.Battle.BattleController)
xlua.private_accessible(CS.GF.Battle.BattleCharacterControllerNew)
xlua.private_accessible(CS.GF.Battle.BattleCharacterData)
xlua.private_accessible(CS.GF.Battle.BattleDynamicData)

local character = nil       -- BattleCharacterControllerNew
local characterData = nil   -- BattleCharacterData
local mCurSkill ={}
local maxX = 5
local minX = -1
local maxY = 2
local minY = -3.6
--Y分量的系数
local speedYPara = 0.02
local isMoving = false
local thisFrameJoyStick = false
local timecount = 0
local textTime
local CountTime = true

local function try(fn)
	local ok, e = pcall(fn)
	if not ok and rawget(_G, "GF_MOD_ERROR") ~= nil then
		GF_MOD_ERROR("mini-game Gunslinger port", e)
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
end
JoyStickMove = function(input)
	if character == nil or input.value <= 0 or characterData:IsDead() then
		return
	end
	thisFrameJoyStick = true
	local here = character.transform.localPosition
	local y = CS.UnityEngine.Mathf.Clamp(
		here.z + math.cos(input.eulerAngle) * float(characterData.realtimeSpeed) * speedYPara * input.value,
		minY,
		maxY
	)
	if y == here.z then
		if isMoving then
			isMoving = false
			character:SetMemberAnimation("wait", 1);
		end
	else
		if isMoving == false then
			isMoving = true
			character:SetMemberAnimation("move", 1);
		end
	end
	character.transform.localPosition = CS.UnityEngine.Vector3(here.x, here.y, y)
end

JoyStickBegin = function(input)

end

JoyStickEnd = function(input)

end

TriggerInvincible = function()

end

--Awake：初始化数据
Awake = function()
	textTime = TextTime:GetComponent(typeof(CS.ExText))
end

local function Setup()
	if character ~= nil then
		return true
	end
	character, characterData = FindDoll('Rico')
	if character == nil then
		return false
	end
	character.reverseSync = true
	CS.GF.Battle.BattleDynamicData.infiScoutDistance = true
	mCurSkill[1] = characterData:GetSkillByID(406601, true)
	mCurSkill[2] = characterData:GetSkillByID(406611, true)
	InitSkill1(SkillLabel1,mCurSkill[1],1)
	return true
end

--Start: 加载组件
Start = function()
	--禁止人物拖动
	CS.BattleInteractionController.isGuideInteractable = false
	CS.BattleInteractionController.isGuideCanNotScale = false
	CS.BattleInteractionController.isGuideCanNotOffset = false
	CS.GF.Battle.SkillUtils.AutoSkill = false

	--注册相机
	self.transform:SetParent(CS.BattleUIController.Instance.transform:Find('UI'),false)

	CS.BattleLuaUtility.SwitchUIManualPannel(false) -- 关闭手动技能面板

	JoyStick:GetComponent(typeof(CS.Joystick)).JoystickMoveHandle = JoyStickMove
	JoyStick:GetComponent(typeof(CS.Joystick)).JoystickEndHandle = JoyStickEnd
	JoyStick:GetComponent(typeof(CS.Joystick)).JoystickBeginHandle = JoyStickBegin
	if not Setup() and rawget(_G, "GF_MOD_ERROR") ~= nil then
		GF_MOD_ERROR("mini-game Gunslinger port", "Rico not in the fight yet; tried again each frame")
	end
end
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
	if CountTime then
		timecount = timecount + CS.UnityEngine.Time.deltaTime
		textTime.text= GetTimeFormat(timecount)
		if characterData.conditionListSelf:GetTierByID(4231) ~= 0 then
			CountTime = false
		end
	end
end
--depose
OnDestroy =function()
	if character ~= nil then
		pcall(function() character.reverseSync = false end)
	end
	pcall(function() CS.GF.Battle.BattleDynamicData.infiScoutDistance = false end)
	character = nil
	characterData = nil
	mCurSkill ={}
end
GetTimeFormat = function(value)
	local value2 = math.floor((value - math.floor(value)) * 10)
	local t = string.format("<size=90>%02d</size>:%01d",math.floor(value),value2)
	return t
end
