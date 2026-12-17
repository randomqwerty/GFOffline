local util = require 'xlua.util'
local panelController = require("2060/OPSPanelController")
xlua.private_accessible(CS.OPSPanelBackGround)

local OnPointerUp = function(self,eventData)
	CS.OPSPanelController.Instance:CancelMission();
end

local get_mapminScale = function(self)
	local a = self.CurrentWith / self.mapSize.x;
	--print("a"..a);
	local b = self.CurrentWith * self.ratio / self.mapSize.y;
	--print("b"..b);
	local scale = CS.UnityEngine.Mathf.Max(a, b);
	--print(scale);
	return CS.UnityEngine.Mathf.Max(scale,allowminscale);
end

local OnDrag = function(self)
	if CS.UnityEngine.Input.touchCount < 2 then
		local mousePos = CS.UnityEngine.Input.mousePosition;
		local x = mousePos.x - self.startPointerPos.x;
		local y = mousePos.y - self.startPointerPos.y;
		x = x+y*0.8;
		self.targetPosition = self.targetPosition + CS.UnityEngine.Vector2(x,y)*self.CurrentWith/CS.UnityEngine.Screen.width;
		self.startPointerPos = CS.UnityEngine.Vector2(mousePos.x,mousePos.y);
		self:UpdateScalePos();
	end
end
-- this client: OnPointerUp is the client's own, which picks and drops map points (the old one closed the
-- mission info on every release, drags included). Blank clicks never reach it here (a player, 2026-12-11: no
-- release seen), so Update watches the mouse: a short click (under 12 px, 0.4 s) on no map point and outside the
-- mission info closes the info; the first decisions are logged ("Division panel click")
local down, downAt, said, pending = nil, 0, 0, nil
local function Vector2Of(v)
	return CS.UnityEngine.Vector2(v.x, v.y);
end
local function Say(text)
	if said < 6 then
		said = said + 1;
		GF_MOD_ERROR("Division panel click", text);
	end
end
local function OverInfo(info, pos)
	local rect = info.transform;
	local canvas = info:GetComponentInParent(typeof(CS.UnityEngine.Canvas));
	local cam = canvas ~= nil and canvas.rootCanvas.worldCamera or nil;
	if canvas ~= nil and canvas.rootCanvas.renderMode == CS.UnityEngine.RenderMode.ScreenSpaceOverlay then
		cam = nil;
	end
	return CS.UnityEngine.RectTransformUtility.RectangleContainsScreenPoint(rect, pos, cam);
end
local function ClickOff(self)
	local Input = CS.UnityEngine.Input;
	local controller = CS.OPSPanelController.Instance;
	if pending ~= nil then
		-- a frame later, so a click that picked another map point (the client's own handlers) is left alone
		local was = pending;
		pending = nil;
		local info = controller.MissionInfoController;
		if info ~= nil and not info:isNull() and info.gameObject.activeInHierarchy and controller.currentSpot == was.spot then
			Say("on blank map: closed");
			controller:CancelMission();
		else
			Say("another map point picked: kept");
		end
	end
	if Input.GetMouseButtonDown(0) then
		down = Vector2Of(Input.mousePosition);
		downAt = CS.UnityEngine.Time.unscaledTime;
		return;
	end
	if not Input.GetMouseButtonUp(0) or down == nil then
		return;
	end
	local pos = Vector2Of(Input.mousePosition);
	local moved = (pos - down).magnitude;
	local quick = CS.UnityEngine.Time.unscaledTime - downAt < 0.4;
	down = nil;
	local info = controller.MissionInfoController;
	if info == nil or info:isNull() or not info.gameObject.activeInHierarchy then
		return;
	end
	if moved > 12 or not quick then
		return;
	end
	if OverInfo(info, pos) then
		Say("on the mission info: kept");
		return;
	end
	local good, hit = pcall(function() return self:GetFirstPickGameObject(pos) end);
	if good and hit ~= nil then
		Say("on map point " .. hit.name .. ": kept");
		return;
	end
	if not good then
		Say("map point check failed: " .. tostring(hit));
	end
	pending = {spot = controller.currentSpot};
end
util.hotfix_ex(CS.OPSPanelBackGround,'Update',function(self)
	self:Update();
	local ok, e = pcall(ClickOff, self);
	if not ok then
		Say("error " .. tostring(e));
	end
end)
util.hotfix_ex(CS.OPSPanelBackGround,'get_mapminScale',get_mapminScale)
util.hotfix_ex(CS.OPSPanelBackGround,'OnDrag',OnDrag)
