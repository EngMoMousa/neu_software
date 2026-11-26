package de.fh.drohne.bodenstation.ui

import android.view.LayoutInflater
import android.view.ViewGroup
import androidx.recyclerview.widget.RecyclerView
import de.fh.drohne.bodenstation.databinding.ItemTargetRowBinding
import de.fh.drohne.bodenstation.vision.MappedTarget
import java.util.Locale

class TargetAdapter(
    private val onClick: (MappedTarget) -> Unit
) : RecyclerView.Adapter<TargetAdapter.ViewHolder>() {

    private var items: List<MappedTarget> = emptyList()

    fun submitList(newItems: List<MappedTarget>) {
        items = newItems
        notifyDataSetChanged()
    }

    override fun onCreateViewHolder(parent: ViewGroup, viewType: Int): ViewHolder {
        val binding = ItemTargetRowBinding.inflate(LayoutInflater.from(parent.context), parent, false)
        return ViewHolder(binding)
    }

    override fun onBindViewHolder(holder: ViewHolder, position: Int) {
        holder.bind(items[position], onClick)
    }

    override fun getItemCount(): Int = items.size

    class ViewHolder(private val binding: ItemTargetRowBinding) : RecyclerView.ViewHolder(binding.root) {
        fun bind(item: MappedTarget, onClick: (MappedTarget) -> Unit) {
            binding.tvObjId.text = item.objectId
            val statusLabel = if (item.status == "confirmed") "bestaetigt" else "vorlaeufig"
            binding.tvObjStatus.text = "$statusLabel · ${item.classLabel}"
            val rel = item.relativePoint
            binding.tvObjX.text = if (rel != null) String.format(Locale.US, "%.1f", rel.x) else "–"
            binding.tvObjY.text = if (rel != null) String.format(Locale.US, "%.1f", rel.y) else "–"
            binding.tvObjViews.text = item.views.toString()
            binding.root.setOnClickListener { onClick(item) }
        }
    }
}
