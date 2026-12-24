package com.urlgrabber.mobile;

import org.json.JSONObject;

public class MediaItem {
    public int index;
    public String name = "";
    public String kind = "";
    public String kindName = "";
    public long size;
    public String sizeText = "";
    public String note = "";
    public int duration;
    public String durationText = "";
    public String engine = "";
    public boolean selected = false;

    public static MediaItem fromJson(JSONObject obj) {
        MediaItem item = new MediaItem();
        item.index = obj.optInt("index");
        item.name = obj.optString("name", "未命名");
        item.kind = obj.optString("kind", "image");
        item.kindName = obj.optString("kindName", "媒体");
        item.size = obj.optLong("size", 0);
        item.sizeText = obj.optString("sizeText", "");
        item.note = obj.optString("note", "");
        item.duration = obj.optInt("duration", 0);
        item.durationText = obj.optString("durationText", "");
        item.engine = obj.optString("engine", "");
        item.selected = false;
        return item;
    }
}
