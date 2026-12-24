package com.urlgrabber.mobile;

import android.content.Context;
import android.graphics.Color;
import android.graphics.drawable.GradientDrawable;
import android.view.LayoutInflater;
import android.view.View;
import android.view.ViewGroup;
import android.widget.BaseAdapter;
import android.widget.CheckBox;
import android.widget.TextView;

import java.util.ArrayList;
import java.util.List;

public class MediaAdapter extends BaseAdapter {
    public interface Listener {
        void onToggle(MediaItem item);
        void onOpen(MediaItem item);
    }

    private final Context context;
    private final List<MediaItem> items;
    private final Listener listener;

    public MediaAdapter(Context context, List<MediaItem> items, Listener listener) {
        this.context = context;
        this.items = items;
        this.listener = listener;
    }

    @Override
    public int getCount() {
        return items.size();
    }

    @Override
    public MediaItem getItem(int position) {
        return items.get(position);
    }

    @Override
    public long getItemId(int position) {
        return position;
    }

    @Override
    public View getView(int position, View convertView, ViewGroup parent) {
        ViewHolder holder;
        if (convertView == null) {
            convertView = LayoutInflater.from(context).inflate(R.layout.item_media, parent, false);
            holder = new ViewHolder();
            holder.root = convertView.findViewById(R.id.itemRoot);
            holder.check = convertView.findViewById(R.id.itemCheck);
            holder.name = convertView.findViewById(R.id.itemName);
            holder.meta = convertView.findViewById(R.id.itemMeta);
            holder.note = convertView.findViewById(R.id.itemNote);
            holder.kind = convertView.findViewById(R.id.itemKind);
            convertView.setTag(holder);
        } else {
            holder = (ViewHolder) convertView.getTag();
        }

        MediaItem item = items.get(position);
        holder.name.setText(item.name);
        List<String> meta = new ArrayList<>();
        if (item.sizeText != null && !item.sizeText.isEmpty()) {
            meta.add(item.sizeText);
        }
        if (item.durationText != null && !item.durationText.isEmpty()) {
            meta.add(item.durationText);
        }
        holder.meta.setText(meta.isEmpty() ? item.kindName : join(" · ", meta));
        holder.note.setText(item.note);
        holder.note.setVisibility(item.note.isEmpty() ? View.GONE : View.VISIBLE);

        holder.kind.setText(item.kindName);
        int bg;
        int fg;
        if ("audio".equals(item.kind)) {
            bg = Color.parseColor("#DCFCE7");
            fg = Color.parseColor("#15803D");
        } else if ("video".equals(item.kind)) {
            bg = Color.parseColor("#FEE2E2");
            fg = Color.parseColor("#B91C1C");
        } else {
            bg = Color.parseColor("#DBEAFE");
            fg = Color.parseColor("#1D4ED8");
        }
        GradientDrawable badge = new GradientDrawable();
        badge.setCornerRadius(dp(20));
        badge.setColor(bg);
        holder.kind.setBackground(badge);
        holder.kind.setTextColor(fg);

        holder.check.setOnCheckedChangeListener(null);
        holder.check.setChecked(item.selected);
        holder.check.setOnCheckedChangeListener((buttonView, isChecked) -> {
            item.selected = isChecked;
            listener.onToggle(item);
        });
        holder.root.setOnClickListener(v -> listener.onOpen(item));
        holder.root.setOnLongClickListener(v -> {
            item.selected = !item.selected;
            notifyDataSetChanged();
            listener.onToggle(item);
            return true;
        });
        return convertView;
    }

    private float dp(int value) {
        return value * context.getResources().getDisplayMetrics().density;
    }

    private static String join(String separator, List<String> parts) {
        StringBuilder builder = new StringBuilder();
        for (int i = 0; i < parts.size(); i++) {
            if (i > 0) {
                builder.append(separator);
            }
            builder.append(parts.get(i));
        }
        return builder.toString();
    }

    private static class ViewHolder {
        View root;
        CheckBox check;
        TextView name;
        TextView meta;
        TextView note;
        TextView kind;
    }
}
